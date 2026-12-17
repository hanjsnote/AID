import io
import json
import logging
from types import SimpleNamespace

import openpyxl
import pytest
from openai import OpenAIError

from aid.report.reader import read_workbook
from aid.report.schema import REPORT_MAP_SCHEMA, parse_report_map
from aid.report.structure import (
    EXAMPLE_OUTPUT,
    MAX_TEXT_CHARS,
    STRUCTURE_PROMPT,
    ReportStructureError,
    check_levels,
    check_ranges,
    interpret_structure,
)

# 보고서 구조 해석(structure.py)이 GPT 답을 검사하고, 틀리면 1번 다시 요청하는지 확인하는 테스트.
# GPT는 가짜 클라이언트로 대신하고, 가짜 엑셀은 openpyxl로 만들어 read_workbook으로 읽는다.

SHEET = "주간보고"
ALL_NULL = {
    "impressions": None, "clicks": None, "cost": None,
    "conversions": None, "reach": None, "landing_page_views": None,
}


def make_xlsx(sheets):
    """{시트 이름: {"A1": 값}} 모양으로 가짜 엑셀 bytes를 만든다."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    for name, values in sheets.items():
        ws = wb.create_sheet(name)

        for coordinate, value in values.items():
            ws[coordinate] = value

    buffer = io.BytesIO()
    wb.save(buffer)

    return buffer.getvalue()


def make_workbook():
    """전주 행(5), 이번 주 행(6)이 있고 10행까지 값이 있는 가짜 보고서를 읽어 돌려준다."""
    return read_workbook(make_xlsx({
        SHEET: {
            "A1": "제목",
            "A4": "매체", "B4": "노출", "C4": "클릭", "D4": "광고비",
            "A5": "알파", "B5": 1000, "C5": 50, "D5": 30000,
            "A6": "알파", "B6": 1200, "C6": 66, "D6": 35200,
            "A10": "의견",
        },
    }))


def columns(**kwargs):
    """열 매핑 dict를 만든다. 적지 않은 지표는 null."""
    return {**ALL_NULL, **kwargs}


def pair_table(sheet=SHEET, prev_row=5, curr_row=6, prev_cols=None, curr_cols=None):
    """전주·이번 주 행으로 짚는 pair 표 dict를 만든다."""
    cols = columns(impressions="B", clicks="C", cost="D")

    return {
        "sheet": sheet, "title": "전주/이번 주", "role": "main", "cost_vat": "unknown",
        "prev_label": None, "curr_label": None,
        "prev_columns": prev_cols or cols,
        "curr_columns": curr_cols or cols,
        "units": [
            {"name": "알파", "level": "media", "prev_row": prev_row, "curr_row": curr_row},
        ],
    }


def series_table(last_row=6):
    """날짜 행으로 이어진 series 표 dict를 만든다."""
    return {
        "sheet": SHEET, "title": "일별", "cost_vat": "unknown", "granularity": "day",
        "date_column": "A", "first_row": 5, "last_row": last_row,
        "unit_name": "알파", "level": "media",
        "columns": columns(impressions="B", clicks="C", cost="D"),
    }


def make_map(report_type="performance", pair=None, row_metric=None, series=None,
             item=None, notes=None, ignored=None):
    """ReportMap 모양의 dict를 만든다. 적지 않은 목록은 비워 둔다."""
    return {
        "report_type": report_type,
        "report_title": None,
        "pair_tables": pair or [],
        "series_tables": series or [],
        "item_tables": item or [],
        "notes": notes or [],
        "ignored": ignored or [],
        "row_metric_tables": row_metric or [],
    }


class FakeClient:
    """OpenAI 대신 정해 둔 답을 차례로 돌려주는 가짜 클라이언트. 요청은 모두 기록한다."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        """요청을 기록하고 다음 답을 돌려준다. 답이 예외면 그대로 낸다."""
        self.requests.append(kwargs)
        answer = self.answers.pop(0)

        if isinstance(answer, Exception):
            raise answer

        text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)

        return SimpleNamespace(output_text=text)


def install(monkeypatch, answers):
    """structure.py가 만드는 OpenAI 클라이언트를 가짜로 바꿔 끼운다."""
    client = FakeClient(answers)
    monkeypatch.setattr("aid.report.structure.OpenAI", lambda: client)

    return client


def same_cell_map():
    """전주와 이번 주가 같은 칸을 가리키는, 틀린 pair 답을 만든다."""
    return make_map(pair=[pair_table(prev_row=5, curr_row=5)])


# 올바른 pair 답을 받으면 ReportMap을 돌려주고 GPT를 1번만 부르는지 확인
def test_structure_returns_report_map(monkeypatch):
    client = install(monkeypatch, [make_map(pair=[pair_table()])])

    result = interpret_structure(make_workbook())

    assert result.report_type == "performance"
    assert result.pair_tables[0].units[0].curr_row == 6
    assert len(client.requests) == 1


# 모델·reasoning·store·스키마·지시문·입력이 정해진 대로 나가고, reasoning 인자가 바뀌어 전달되는지 확인
def test_structure_request_settings(monkeypatch):
    client = install(monkeypatch, [make_map(pair=[pair_table()])] * 2)
    workbook = make_workbook()

    interpret_structure(workbook)
    interpret_structure(workbook, reasoning="low")

    request = client.requests[0]
    assert request["model"] == "gpt-6-luna"
    assert request["reasoning"] == {"effort": "medium"}
    assert request["store"] is False
    assert request["text"]["format"]["strict"] is True
    assert request["text"]["format"]["schema"] == REPORT_MAP_SCHEMA
    assert request["instructions"] == STRUCTURE_PROMPT
    assert request["input"] == "아래 보고서의 표 위치 지도를 만들어.\n\n" + workbook.to_text()
    assert client.requests[1]["reasoning"] == {"effort": "low"}


# 프롬프트의 예시 정답이 형식 검사를 통과하는지 확인
def test_structure_example_output_is_valid():
    result = parse_report_map(EXAMPLE_OUTPUT)

    assert result.report_type == "performance"
    assert len(result.pair_tables) == 2


# 프롬프트에 예시 JSON이 들어가고 자리 표시가 남지 않았는지 확인
def test_structure_prompt_contains_example():
    assert json.dumps(EXAMPLE_OUTPUT, ensure_ascii=False) in STRUCTURE_PROMPT
    assert "{EXAMPLE_OUTPUT}" not in STRUCTURE_PROMPT


# 같은 칸 오류 뒤 이유를 알려 다시 요청해 성공하고, 경고 로그에는 이유만 남는지 확인
def test_structure_retries_on_schema_error(monkeypatch, caplog):
    client = install(monkeypatch, [same_cell_map(), make_map(pair=[pair_table()])])

    with caplog.at_level(logging.WARNING):
        result = interpret_structure(make_workbook())

    assert result.pair_tables[0].units[0].prev_row == 5
    assert len(client.requests) == 2

    retry_input = client.requests[1]["input"]
    assert [message["role"] for message in retry_input] == ["user", "assistant", "user"]
    assert retry_input[1]["content"] == json.dumps(same_cell_map(), ensure_ascii=False)
    assert "두 기간이 같은 칸을 가리켜요" in retry_input[2]["content"]
    assert retry_input[2]["content"].startswith("이전 답은 다음 이유로 사용할 수 없어: ")
    assert "같은 규칙으로 고친 JSON 전체를 다시 답해." in retry_input[2]["content"]

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "두 기간이 같은 칸을 가리켜요" in warnings[0].getMessage()
    assert "알파" not in warnings[0].getMessage()


# 행이 읽은 범위 밖이면 다시 요청해 성공하는지 확인
def test_structure_retries_on_range_error(monkeypatch):
    client = install(monkeypatch, [
        make_map(pair=[pair_table(curr_row=99)]),
        make_map(pair=[pair_table()]),
    ])

    result = interpret_structure(make_workbook())

    assert result.pair_tables[0].units[0].curr_row == 6
    assert len(client.requests) == 2
    assert "읽은 범위 밖의 행이에요" in client.requests[1]["input"][2]["content"]


# JSON이 아닌 답 뒤 다시 요청하는지 확인
def test_structure_retries_on_invalid_json(monkeypatch):
    client = install(monkeypatch, ["not json", make_map(pair=[pair_table()])])

    result = interpret_structure(make_workbook())

    assert result.report_type == "performance"
    assert len(client.requests) == 2
    assert client.requests[1]["input"][1]["content"] == "not json"


# 두 번 다 틀리면 해석 실패 에러를 내고 GPT를 2번만 부르는지 확인
def test_structure_fails_after_two_errors(monkeypatch):
    client = install(monkeypatch, [same_cell_map(), same_cell_map()])

    with pytest.raises(ReportStructureError) as error:
        interpret_structure(make_workbook())

    assert str(error.value) == "보고서 구조를 해석하지 못했어요"
    assert len(client.requests) == 2


# 좌표 텍스트가 상한을 넘으면 GPT를 부르지 않는지 확인
def test_structure_rejects_too_long_text(monkeypatch):
    client = install(monkeypatch, [])
    values = {
        f"{column}{row}": "가" * 100
        for row in range(1, 201)
        for column in "ABC"
    }
    workbook = read_workbook(make_xlsx({SHEET: values}))
    assert len(workbook.to_text()) > MAX_TEXT_CHARS

    with pytest.raises(ReportStructureError) as error:
        interpret_structure(workbook)

    assert str(error.value) == "보고서가 너무 커서 분석할 수 없어요"
    assert client.requests == []


# SNS 보고서는 다시 요청 없이 거절하는지 확인
def test_structure_rejects_sns_report(monkeypatch):
    client = install(monkeypatch, [make_map(report_type="sns")])

    with pytest.raises(ReportStructureError) as error:
        interpret_structure(make_workbook())

    assert str(error.value) == "지원하지 않는 보고서예요"
    assert len(client.requests) == 1


# 광고 보고서가 아니면 다시 요청 없이 거절하는지 확인
def test_structure_rejects_unknown_report(monkeypatch):
    client = install(monkeypatch, [make_map(report_type="unknown")])

    with pytest.raises(ReportStructureError) as error:
        interpret_structure(make_workbook())

    assert str(error.value) == "지원하지 않는 보고서예요"
    assert len(client.requests) == 1


# 소재 표와 의견만 있고 비교할 표가 없으면 다시 요청 없이 거절하는지 확인
def test_structure_rejects_no_compare_tables(monkeypatch):
    item = {
        "sheet": SHEET, "title": "소재", "period_label": None, "item_column": "A",
        "first_row": 5, "last_row": 6,
        "columns": columns(impressions="B"),
    }
    note = {"sheet": SHEET, "title": "의견", "column": "A", "first_row": 10, "last_row": 10}
    client = install(monkeypatch, [make_map(item=[item], notes=[note])])

    with pytest.raises(ReportStructureError) as error:
        interpret_structure(make_workbook())

    assert str(error.value) == "보고서에서 비교할 표를 찾지 못했어요"
    assert len(client.requests) == 1


# 리워드형 보고서는 series 표가 있으면 통과하는지 확인
def test_structure_accepts_reward_report(monkeypatch):
    install(monkeypatch, [make_map(report_type="reward", series=[series_table()])])

    result = interpret_structure(make_workbook())

    assert result.report_type == "reward"
    assert result.series_tables[0].last_row == 6


# GPT 호출 오류를 바꾸거나 다시 요청하지 않고 그대로 올려 보내는지 확인
def test_structure_openai_error_propagates(monkeypatch):
    client = install(monkeypatch, [OpenAIError("fail")])

    with pytest.raises(OpenAIError):
        interpret_structure(make_workbook())

    assert len(client.requests) == 1


# 없는 시트를 경로와 함께 거절하고, 문구에 시트 이름이 없으며 ignored는 검사하지 않는지 확인
def test_check_ranges_unknown_sheet():
    report = parse_report_map(make_map(
        pair=[pair_table(sheet="없는시트")],
        ignored=[{"sheet": "또없는시트", "title": "예산"}],
    ))

    with pytest.raises(ValueError) as error:
        check_ranges(report, make_workbook())

    assert str(error.value) == "pair_tables[0]: 없는 시트예요"

    ok = parse_report_map(make_map(
        pair=[pair_table()],
        ignored=[{"sheet": "또없는시트", "title": "예산"}],
    ))
    check_ranges(ok, make_workbook())


# pair의 행이 읽은 마지막 행(10)보다 크면 경로와 함께 거절하는지 확인
def test_check_ranges_pair_row_out_of_range():
    workbook = make_workbook()
    check_ranges(parse_report_map(make_map(pair=[pair_table(curr_row=10)])), workbook)

    report = parse_report_map(make_map(pair=[pair_table(curr_row=11)]))

    with pytest.raises(ValueError) as error:
        check_ranges(report, workbook)

    assert str(error.value) == "pair_tables[0].units[0].curr_row: 읽은 범위 밖의 행이에요"


# row_metric의 rows 값이 읽은 마지막 행보다 크면 거절하는지 확인
def test_check_ranges_row_metric_row_out_of_range():
    table = {
        "sheet": SHEET, "title": "지표 행", "role": "main", "cost_vat": "unknown",
        "prev_label": None, "curr_label": None, "prev_column": "B", "curr_column": "C",
        "units": [{
            "name": "알파", "level": "media",
            "rows": {**ALL_NULL, "impressions": 5, "clicks": 99},
        }],
    }
    report = parse_report_map(make_map(row_metric=[table]))

    with pytest.raises(ValueError) as error:
        check_ranges(report, make_workbook())

    assert str(error.value) == (
        "row_metric_tables[0].units[0].rows.clicks: 읽은 범위 밖의 행이에요"
    )


# series의 last_row가 읽은 마지막 행보다 크면 거절하는지 확인
def test_check_ranges_series_last_row_out_of_range():
    report = parse_report_map(make_map(series=[series_table(last_row=50)]))

    with pytest.raises(ValueError) as error:
        check_ranges(report, make_workbook())

    assert str(error.value) == "series_tables[0].last_row: 읽은 범위 밖의 행이에요"


# 40번째 열(AN)은 통과하고 41번째 열(AO)은 거절하는지 확인
def test_check_ranges_column_out_of_range():
    workbook = make_workbook()
    ok_cols = columns(impressions="AN", clicks="C", cost="D")
    check_ranges(parse_report_map(make_map(pair=[pair_table(curr_cols=ok_cols)])), workbook)

    bad_cols = columns(impressions="AO", clicks="C", cost="D")
    report = parse_report_map(make_map(pair=[pair_table(curr_cols=bad_cols)]))

    with pytest.raises(ValueError) as error:
        check_ranges(report, workbook)

    assert str(error.value) == "pair_tables[0].curr_columns.impressions: 읽은 범위 밖의 열이에요"


def total_series(level="total"):
    """level만 바꾼 series 표 dict를 만든다. total이면 이름을 "전체"로 둔다."""
    name = "전체" if level == "total" else "알파"

    return {**series_table(), "unit_name": name, "level": level}


# main 표에 total이 하나(series total 1 + media 2)면 통과하는지 확인
def test_check_levels_allows_single_total():
    report = parse_report_map(make_map(
        series=[total_series("total"), total_series("media"), total_series("media")],
    ))

    check_levels(report)


# main 표에 total이 둘(series 2개 모두 total)이면 거절하는지 확인
def test_check_levels_rejects_two_main_totals():
    report = parse_report_map(make_map(series=[total_series(), total_series()]))

    with pytest.raises(ValueError) as error:
        check_levels(report)

    assert "total 단위가 2개" in str(error.value)


# 검증(check) 표의 total은 세지 않는지 확인 (pair main total 1 + pair check total 1)
def test_check_levels_ignores_check_tables():
    total_unit = {"name": "전체", "level": "total", "prev_row": 5, "curr_row": 6}
    main = {**pair_table(), "units": [total_unit]}
    check = {**pair_table(), "role": "check", "units": [total_unit]}

    check_levels(parse_report_map(make_map(pair=[main, check])))


# 첫 답이 total 2개면 이유를 붙여 1번 다시 요청하고, 고친 답(media 2)을 쓰는지 확인
def test_interpret_retries_when_two_totals(monkeypatch):
    client = install(monkeypatch, [
        make_map(series=[total_series(), total_series()]),
        make_map(series=[total_series("media"), total_series("media")]),
    ])

    result = interpret_structure(make_workbook())

    assert [table.level for table in result.series_tables] == ["media", "media"]
    assert len(client.requests) == 2
    assert "total 단위가 2개" in client.requests[1]["input"][2]["content"]


# 다시 요청한 답도 total 2개면 해석 실패로 끝나고 GPT를 2번만 부르는지 확인
def test_interpret_fails_when_two_totals_twice(monkeypatch):
    two_totals = make_map(series=[total_series(), total_series()])
    client = install(monkeypatch, [two_totals, two_totals])

    with pytest.raises(ReportStructureError) as error:
        interpret_structure(make_workbook())

    assert str(error.value) == "보고서 구조를 해석하지 못했어요"
    assert len(client.requests) == 2
