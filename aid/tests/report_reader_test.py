import io
from datetime import date, datetime

import openpyxl
import pytest

from aid.report.compute import UnitMetrics, analyze_report
from aid.report.reader import (
    MAX_FILE_BYTES,
    ReportReadError,
    read_workbook,
)
from aid.report.schema import PairTable, PairUnit, ReportMap

# 엑셀 bytes를 읽어 좌표 텍스트와 값 조회기를 만드는 reader.py를 확인하는 테스트.
# 가짜 엑셀은 openpyxl.Workbook으로 만들어 BytesIO에 저장한 bytes로 쓴다.

TODAY = date(2026, 12, 15)


def make_xlsx(sheets, merges=None, hidden=()):
    """{시트 이름: {"A1": 값}} 모양으로 가짜 엑셀 bytes를 만든다. merges는 {시트 이름: [범위]}."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    for name, values in sheets.items():
        ws = wb.create_sheet(name)

        for coordinate, value in values.items():
            ws[coordinate] = value

        for text in (merges or {}).get(name, []):
            ws.merge_cells(text)

        if name in hidden:
            ws.sheet_state = "hidden"

    buffer = io.BytesIO()
    wb.save(buffer)

    return buffer.getvalue()


# 읽은 칸 값을 시트·열·행으로 꺼낼 수 있는지 확인
def test_read_workbook_cells_and_get():
    data = make_xlsx({"주간": {"A1": "매체", "B2": 1500, "C3": 0.5}})

    book = read_workbook(data)

    assert book.get("주간", "A", 1) == "매체"
    assert book.get("주간", "B", 2) == 1500
    assert book.get("주간", "C", 3) == 0.5
    assert book.get("주간", "D", 1) is None
    assert book.get("없는시트", "A", 1) is None


# 좌표 텍스트가 정한 형식으로 나오는지 확인
def test_read_workbook_text_format():
    data = make_xlsx(
        {
            "주간": {"A1": "매체", "B1": "노출", "A4": "매체A", "C4": 100},
            "요약": {"B2": "합계"},
        }
    )

    text = read_workbook(data).to_text()

    assert text == (
        "## 시트: 주간\n"
        "1 | A:매체 | B:노출\n"
        "4 | A:매체A | C:100\n"
        "\n"
        "## 시트: 요약\n"
        "2 | B:합계"
    )


# 숫자·날짜는 텍스트에서만 줄이고 get은 원래 값인지 확인
def test_read_workbook_value_text():
    values = {
        "A1": 0.012345678,
        "A2": 12345.0,
        "A3": datetime(2026, 12, 1),
        "A4": datetime(2026, 12, 1, 14, 30),
        "A5": True,
    }
    book = read_workbook(make_xlsx({"주간": values}))

    text = book.to_text()

    for expected in ("A:0.0123", "A:12345", "A:2026-12-01", "A:2026-12-01 14:30", "A:TRUE"):
        assert expected in text

    assert book.get("주간", "A", 1) == 0.012345678
    assert book.get("주간", "A", 3) == datetime(2026, 12, 1)
    assert book.get("주간", "A", 4) == datetime(2026, 12, 1, 14, 30)
    assert book.get("주간", "A", 5) is True


# 긴 글은 텍스트에서 자르고 줄바꿈을 공백으로 바꾸는지 확인
def test_read_workbook_long_text_truncated():
    long_text = "가나다라마\n" * 30
    book = read_workbook(make_xlsx({"주간": {"A1": long_text}}))

    line = book.to_text().split("\n")[1]

    assert line.startswith("1 | A:")
    assert line.endswith("…")
    assert len(line) == len("1 | A:") + 100 + 1
    assert book.get("주간", "A", 1) == long_text


# 병합 범위 전체에 왼쪽 위 값이 채워지는지 확인
def test_read_workbook_merged_cells_filled():
    data = make_xlsx(
        {"주간": {"B8": "매체A", "C2": "전주", "E9": 1}},
        merges={"주간": ["B8:B9", "C2:D2"]},
    )

    book = read_workbook(data)

    assert book.get("주간", "B", 9) == "매체A"
    assert book.get("주간", "D", 2) == "전주"
    lines = book.to_text().split("\n")

    assert "2 | C~D:전주" in lines
    assert "8 | B(~9행):매체A" in lines
    assert "9 | E:1" in lines
    assert not any(line.startswith("9 |") and "매체A" in line for line in lines)


# 넓은 병합 범위는 텍스트에 한 번만 나오고 다른 칸은 그대로 나오는지 확인
def test_read_workbook_merged_text_once():
    long_text = "긴글" * 60
    data = make_xlsx(
        {"주간": {"B2": long_text, "B9": "구분", "E9": "값"}},
        merges={"주간": ["B2:M7", "B9:D9"]},
    )

    book = read_workbook(data)
    text = book.to_text()
    lines = text.split("\n")

    assert text.count("긴글") == 50
    assert lines[1].startswith("2 | B~M(~7행):")
    assert not any(line.startswith(f"{row} |") for row in range(3, 8) for line in lines)
    assert "9 | B~D:구분 | E:값" in lines
    assert book.get("주간", "M", 7) == long_text


# 병합 범위가 읽은 행보다 길면 읽은 행까지만 채우는지 확인
def test_read_workbook_merged_within_read_rows():
    values = {"B2": "그룹", "C2": 1, "C3": 2, "C4": 3, "C5": 4}
    data = make_xlsx({"주간": values}, merges={"주간": ["B2:B400"]})

    book = read_workbook(data)

    assert book.get("주간", "B", 5) == "그룹"
    assert book.get("주간", "B", 100) is None


# 빈 행이 20개 연속이면 그 뒤는 읽지 않는지 확인
def test_read_workbook_empty_rows_stop():
    data = make_xlsx({"주간": {"A1": 1, "A2": 2, "A3": 3, "A30": 30}})

    book = read_workbook(data)

    assert book.get("주간", "A", 30) is None
    assert book.get("주간", "A", 3) == 3
    assert "30 |" not in book.to_text()


# 300행·40열 밖은 읽지 않는지 확인
def test_read_workbook_row_and_column_limits():
    values = {f"A{row}": row for row in range(1, 301)}
    values["AN300"] = "끝"
    values["A301"] = "넘침"
    values["AO1"] = "넘침"
    book = read_workbook(make_xlsx({"주간": values}))

    assert book.get("주간", "AN", 300) == "끝"
    assert book.get("주간", "A", 301) is None
    assert book.get("주간", "AO", 1) is None


# 숨긴 시트는 읽지 않는지 확인
def test_read_workbook_skips_hidden_sheets():
    data = make_xlsx(
        {"보임": {"A1": 1}, "숨김": {"A1": 2}}, hidden=("숨김",)
    )

    book = read_workbook(data)

    assert book.sheet_names == ("보임",)
    assert book.get("숨김", "A", 1) is None


# 시트는 앞에서부터 10개까지만 읽는지 확인
def test_read_workbook_sheet_limit():
    names = [f"시트{number}" for number in range(12)]
    book = read_workbook(make_xlsx({name: {"A1": 1} for name in names}))

    assert len(book.sheet_names) == 10
    assert book.sheet_names == tuple(names[:10])


# 시트 이름 앞뒤 공백을 잘라 다루는지 확인
def test_read_workbook_strips_sheet_name():
    data = make_xlsx({"요약 ": {"B2": 7, "C3": "합계"}}, merges={"요약 ": ["C3:D3"]})

    book = read_workbook(data)

    assert book.sheet_names == ("요약",)
    assert book.get("요약", "B", 2) == 7
    assert book.get(" 요약 ", "B", 2) == 7
    assert book.get("요약", "D", 3) == "합계"


# 5MB를 넘으면 거절하는지 확인
def test_read_workbook_too_large():
    with pytest.raises(ReportReadError) as error:
        read_workbook(b"x" * (MAX_FILE_BYTES + 1))

    assert "5MB" in str(error.value)


# 엑셀이 아니면 거절하는지 확인
def test_read_workbook_not_excel():
    with pytest.raises(ReportReadError) as error:
        read_workbook(b"hello")

    assert str(error.value).startswith("엑셀 파일을 읽지 못했어요")


# 값이 하나도 없으면 거절하는지 확인
def test_read_workbook_no_content():
    with pytest.raises(ReportReadError) as error:
        read_workbook(make_xlsx({"빈시트": {}}))

    assert str(error.value) == "내용이 있는 시트를 찾지 못했어요"


# 읽은 결과를 compute에 넣어 끝까지 계산되는지 확인
def test_read_workbook_with_analyze_report():
    values = {
        "A3": "매체A",
        "B3": 1000, "C3": 10, "D3": 5000,
        "B4": 1500, "C4": 20, "D4": 6000,
        "A5": "매체B",
        "B5": 2000, "C5": 30, "D5": 8000,
        "B6": 2500, "C6": 50, "D6": 9000,
    }
    data = make_xlsx({"요약": values}, merges={"요약": ["A3:A4", "A5:A6"]})
    book = read_workbook(data)
    columns = {"impressions": "B", "clicks": "C", "cost": "D"}
    table = PairTable(
        sheet="요약",
        title="주간 비교",
        role="main",
        cost_vat="unknown",
        prev_label=None,
        curr_label=None,
        prev_columns=columns,
        curr_columns=columns,
        units=(
            PairUnit(name="매체A", level="media", prev_row=3, curr_row=4),
            PairUnit(name="매체B", level="media", prev_row=5, curr_row=6),
        ),
    )
    report_map = ReportMap(
        report_type="performance",
        report_title=None,
        pair_tables=(table,),
        series_tables=(),
        item_tables=(),
        notes=(),
        ignored=(),
    )

    result = analyze_report(report_map, book, TODAY)

    assert len(result) == 3
    assert all(isinstance(unit, UnitMetrics) for unit in result)
    assert [unit.name for unit in result] == ["전체(매체 합산)", "매체A", "매체B"]
    impressions = result[0].rows[0]
    assert (impressions.prev, impressions.curr) == (3000, 4000)
