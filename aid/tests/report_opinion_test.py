import json
from types import SimpleNamespace

import pytest
from openai import OpenAIError

from aid.report.opinion import (
    MAX_LINE_CHARS,
    MAX_NOTE_CHARS,
    NO_PERIOD_LABEL,
    OPINION_MODEL,
    OPINION_PROMPT,
    OPINION_REASONING,
    OPINION_SCHEMA,
    ItemRow,
    ItemSelection,
    NoteText,
    OpinionMaterials,
    OpinionResult,
    TableOpinion,
    attach_opinions,
    build_opinion_input,
    collect_materials,
    generate_opinions,
    parse_opinion,
    read_item_table,
    read_note,
)
from aid.report.schema import ItemTable, NoteRange, ReportMap

# aid/report/opinion.py(소재·키워드 표와 의견 칸에서 AI 의견 재료 모으기)를 확인하는 테스트.
# 실제 엑셀 대신 dict로 만든 가짜 셀 조회기를 쓴다.

SHEET = "소재"
FULL_COLUMNS = {
    "impressions": "B",
    "clicks": "C",
    "cost": "D",
    "conversions": "E",
}
CTR_COLUMNS = {"impressions": "B", "clicks": "C"}


class FakeCells:
    """(시트, 열, 행) → 값을 담아 두고 get으로 꺼내 주는 가짜 셀 조회기."""

    def __init__(self, data):
        self.data = data

    def get(self, sheet, column, row):
        """칸 값을 돌려준다. 없으면 None."""

        return self.data.get((sheet, column, row))


def build_cells(rows, sheet=SHEET, first_row=2):
    """행 목록(이름, 노출, 클릭, 비용, 전환)을 A~E 열 가짜 셀로 만든다. 값이 None이면 칸을 비운다."""

    data = {}

    for offset, row in enumerate(rows):
        for column, value in zip("ABCDE", row):
            if value is not None:
                data[(sheet, column, first_row + offset)] = value

    return FakeCells(data)


def make_table(rows, columns=None, period_label="12월 1주", sheet=SHEET, first_row=2):
    """행 개수에 맞는 ItemTable을 만든다."""

    return ItemTable(
        sheet=sheet,
        title="소재별 성과",
        period_label=period_label,
        item_column="A",
        first_row=first_row,
        last_row=first_row + len(rows) - 1,
        columns=FULL_COLUMNS if columns is None else columns,
    )


def ctr_rows(count, impressions=10000):
    """클릭이 100씩 늘어 CTR이 항목 번호 순으로 높아지는 행 목록."""

    return [(f"소재{i}", impressions, i * 100, None, None) for i in range(1, count + 1)]


def names(rows):
    """ItemRow 목록의 이름만 뽑는다."""

    return [row.name for row in rows]


# 전환 열 없는 8개 항목: CTR 높은 순 상위 3개, 낮은 것부터 하위 3개, sort_by ctr
def test_item_ctr_top_and_bottom():
    rows = ctr_rows(8)
    result = read_item_table(make_table(rows, CTR_COLUMNS), build_cells(rows))

    assert result.sort_by == "ctr"
    assert names(result.top) == ["소재8", "소재7", "소재6"]
    assert names(result.bottom) == ["소재1", "소재2", "소재3"]
    assert result.excluded_count == 0
    assert result.basis == "CTR 기준 상위 3개·하위 3개"


# 노출 999 항목이 섞이면 제외하고 excluded_count 1, basis에 "노출 1,000 미만 1개 제외"
def test_item_ctr_excludes_low_impressions():
    rows = ctr_rows(4) + [("적은노출", 999, 500, None, None)]
    result = read_item_table(make_table(rows, CTR_COLUMNS), build_cells(rows))

    assert "적은노출" not in names(result.top)
    assert result.excluded_count == 1
    assert result.basis == "CTR 기준 항목 4개 전부 · 노출 1,000 미만 1개 제외"


# 항목 5개면 top 5개 전부, bottom은 비고, basis "CTR 기준 항목 5개 전부"
def test_item_all_rows_when_six_or_less():
    rows = ctr_rows(5)
    result = read_item_table(make_table(rows, CTR_COLUMNS), build_cells(rows))

    assert len(result.top) == 5
    assert result.bottom == ()
    assert result.basis == "CTR 기준 항목 5개 전부"


# 전환·비용이 있으면 CPA 낮은 순으로 고르고 values에 전환수·CPA가 들어간다
def test_item_cpa_sort():
    rows = [
        ("A", 10000, 100, 10000, 10),
        ("B", 10000, 100, 5000, 10),
        ("C", 10000, 100, 20000, 10),
    ]
    result = read_item_table(make_table(rows), build_cells(rows))

    assert result.sort_by == "cpa"
    assert names(result.top) == ["B", "A", "C"]
    assert result.top[0].values["전환수"] == "10"
    assert result.top[0].values["CPA"] == "500"
    assert result.top[0].values["CPC"] == "50"


# 전환 0 항목과 비용 0 항목은 CPA 후보에서 빠지고 basis에 "전환·비용 0인 항목"이 적힌다
def test_item_cpa_excludes_zero_conversions():
    rows = [
        ("A", 10000, 100, 10000, 10),
        ("B", 10000, 100, 4000, 5),
        ("전환없음", 10000, 100, 5000, 0),
        ("비용없음", 10000, 100, 0, 3),
    ]
    result = read_item_table(make_table(rows), build_cells(rows))

    assert result.sort_by == "cpa"
    assert names(result.top) == ["B", "A"]
    assert result.excluded_count == 2
    assert result.basis == "CPA 기준 항목 2개 전부 · 전환·비용 0인 항목 2개 제외"


# 전환이 모두 0이면 CTR 기준으로 돌아가고, 제외 개수는 CTR 기준으로 다시 센다
def test_item_cpa_falls_back_to_ctr():
    rows = [
        ("A", 10000, 100, 5000, 0),
        ("B", 10000, 300, 5000, 0),
        ("C", 500, 10, 5000, 0),
    ]
    result = read_item_table(make_table(rows), build_cells(rows))

    assert result.sort_by == "ctr"
    assert names(result.top) == ["B", "A"]
    assert result.excluded_count == 1
    assert "전환수" not in result.top[0].values


# 합계·Sub Total·Grand Total·TOTAL·빈 이름 행은 빠지고 "totalcare" 항목은 남는다
def test_item_skips_total_and_empty_name():
    rows = [
        ("합계", 90000, 900, None, None),
        ("Sub Total", 90000, 900, None, None),
        ("Grand Total", 90000, 900, None, None),
        ("TOTAL", 90000, 900, None, None),
        ("총계", 90000, 900, None, None),
        (None, 10000, 400, None, None),
        ("   ", 10000, 500, None, None),
        ("totalcare", 10000, 200, None, None),
        ("A", 10000, 100, None, None),
    ]
    result = read_item_table(make_table(rows, CTR_COLUMNS), build_cells(rows))

    assert names(result.top) == ["totalcare", "A"]


# 클릭 칸이 #VALUE!처럼 읽을 수 없는 행은 빠진다
def test_item_skips_unreadable_values():
    rows = [
        ("A", 10000, 100, None, None),
        ("깨짐", 10000, "#VALUE!", None, None),
        ("B", 10000, 200, None, None),
    ]
    result = read_item_table(make_table(rows, CTR_COLUMNS), build_cells(rows))

    assert names(result.top) == ["B", "A"]


# 모든 항목이 노출 1,000 미만이면 고를 항목이 없어 None
def test_item_none_without_candidates():
    rows = [("A", 999, 10, None, None), ("B", 500, 20, None, None)]

    assert read_item_table(make_table(rows, CTR_COLUMNS), build_cells(rows)) is None


# 클릭 열이 없고 전환 열도 없으면 어느 기준도 못 써서 None
def test_item_none_without_required_columns():
    rows = [("A", 10000, None, 5000, None), ("B", 20000, None, 6000, None)]
    columns = {"impressions": "B", "cost": "D"}

    assert read_item_table(make_table(rows, columns), build_cells(rows)) is None


# period_label이 None이거나 비어 있으면 "기간 표시 없음"
def test_item_default_period_label():
    rows = ctr_rows(2)
    cells = build_cells(rows)

    assert read_item_table(make_table(rows, CTR_COLUMNS, period_label=None), cells).period_label == NO_PERIOD_LABEL
    assert read_item_table(make_table(rows, CTR_COLUMNS, period_label="  "), cells).period_label == NO_PERIOD_LABEL
    assert read_item_table(make_table(rows, CTR_COLUMNS), cells).period_label == "12월 1주"


# 노출 52300·클릭 1240이면 "52,300"·"1,240"·CTR "2.37%", CPA 정렬에서 노출 0 항목의 CTR은 "-"
def test_item_display_values():
    rows = [("A", 52300, 1240, None, None)]
    result = read_item_table(make_table(rows, CTR_COLUMNS), build_cells(rows))

    assert result.top[0].values == {"노출수": "52,300", "클릭수": "1,240", "CTR": "2.37%"}

    cpa_rows = [("노출없음", 0, 0, 1000, 5)]
    cpa_result = read_item_table(make_table(cpa_rows), build_cells(cpa_rows))

    assert cpa_result.top[0].values["CTR"] == "-"
    assert cpa_result.top[0].values["CPC"] == "-"
    assert cpa_result.top[0].values["CPA"] == "200"


def make_note(first_row=1, last_row=4, sheet="의견"):
    """A열 의견 칸 범위를 만든다."""

    return NoteRange(sheet=sheet, title="담당자 의견", column="A", first_row=first_row, last_row=last_row)


# 같은 글이 3행 반복되고 뒤에 다른 글이 오면 한 번씩만, 줄바꿈으로 합친다
def test_note_dedupes_merged_lines():
    cells = FakeCells({
        ("의견", "A", 1): "  노출이 늘었어요  ",
        ("의견", "A", 2): "노출이 늘었어요",
        ("의견", "A", 3): "노출이 늘었어요",
        ("의견", "A", 4): "전환은 줄었어요",
    })
    result = read_note(make_note(), cells)

    assert result.title == "담당자 의견"
    assert result.text == "노출이 늘었어요\n전환은 줄었어요"


# 2,500자 글은 2,000자까지만 남기고 끝에 "…"를 붙인다
def test_note_truncates_long_text():
    cells = FakeCells({("의견", "A", 1): "가" * 2500})
    result = read_note(make_note(1, 1), cells)

    assert result.text == "가" * MAX_NOTE_CHARS + "…"


# 빈 칸뿐이면 None
def test_note_none_when_empty():
    cells = FakeCells({("의견", "A", 2): "   "})

    assert read_note(make_note(), cells) is None


def make_report_map(item_tables, notes):
    """항목 표와 의견 칸만 채운 ReportMap을 만든다."""

    return ReportMap(
        report_type="performance",
        report_title=None,
        pair_tables=(),
        series_tables=(),
        item_tables=tuple(item_tables),
        notes=tuple(notes),
        ignored=(),
    )


# 항목 표 3개(그중 1개는 결과 없음)와 의견 1개를 주면 순서를 지키고 None은 빠지며 has_material이 True
def test_collect_materials_order():
    first = ctr_rows(2)
    empty = [("A", 10, 1, None, None)]
    last = ctr_rows(3)
    data = {}
    data.update(build_cells(first, sheet="s1").data)
    data.update(build_cells(empty, sheet="s2").data)
    data.update(build_cells(last, sheet="s3").data)
    data[("의견", "A", 1)] = "좋아요"
    report_map = make_report_map(
        [
            make_table(first, CTR_COLUMNS, sheet="s1"),
            make_table(empty, CTR_COLUMNS, sheet="s2"),
            make_table(last, CTR_COLUMNS, sheet="s3"),
        ],
        [make_note(1, 1)],
    )
    result = collect_materials(report_map, FakeCells(data))

    assert [len(item.top) for item in result.items] == [2, 3]
    assert [note.text for note in result.notes] == ["좋아요"]
    assert result.has_material is True


# 항목 표도 의견 칸도 없으면 has_material이 False
def test_collect_materials_empty():
    result = collect_materials(make_report_map([], []), FakeCells({}))

    assert result.items == ()
    assert result.notes == ()
    assert result.has_material is False


def make_selection(title="소재", sort_by="ctr", bottom=()):
    """입력 글·검사 테스트용 ItemSelection을 만든다."""

    row = ItemRow(
        "봄 배너",
        {"노출수": "52,300", "클릭수": "1,240", "CTR": "2.37%", "CPC": "410"},
    )
    other = ItemRow("신상 영상", {"노출수": "31,000", "클릭수": "600"})

    return ItemSelection(
        table_title=title,
        period_label="12월 1주",
        sort_by=sort_by,
        top=(row, other),
        bottom=tuple(bottom),
        excluded_count=0,
        basis="CTR 기준 항목 2개 전부",
    )


def make_materials(tables=2, notes=1):
    """표 tables개, 의견 칸 notes개를 가진 OpinionMaterials를 만든다."""

    return OpinionMaterials(
        items=tuple(make_selection(f"표{i}") for i in range(tables)),
        notes=tuple(NoteText(f"칸{i}", f"글{i}") for i in range(notes)),
    )


def valid_data():
    """표 2개에 맞는 올바른 출력 dict를 만든다."""

    return {
        "opinions": [
            {"table_index": 0, "lines": ["하나", "둘"]},
            {"table_index": 1, "lines": ["하나", "둘", "셋"]},
        ],
    }


# 표 1개(항목 2개)와 의견 칸 1개를 넣으면 표 글만 형식대로 나오고 의견 칸 글은 들어가지 않는다
def test_opinion_input_has_tables_only():
    materials = OpinionMaterials(
        items=(make_selection("소재별 성과"),),
        notes=(NoteText("담당자 의견", "예산을 집중했어요"),),
    )

    assert build_opinion_input(materials) == (
        "[표 0] 소재별 성과 · 기간: 12월 1주\n"
        "정렬 기준: CTR(높을수록 좋음)\n"
        "기준: CTR 기준 항목 2개 전부\n"
        "좋은 항목:\n"
        "- 봄 배너: 노출수 52,300 · 클릭수 1,240 · CTR 2.37% · CPC 410\n"
        "- 신상 영상: 노출수 31,000 · 클릭수 600"
    )
    assert "의견 칸" not in build_opinion_input(materials)
    assert build_opinion_input(OpinionMaterials((), ())) == ""
    assert "CPA(낮을수록 좋음)" in build_opinion_input(
        OpinionMaterials((make_selection(sort_by="cpa"),), ())
    )


# bottom이 있는 표에만 "나쁜 항목(가장 나쁜 것부터):" 묶음이 붙는다
def test_opinion_input_bottom_only_when_split():
    bad = ItemRow("나쁜 소재", {"CTR": "0.10%"})
    materials = OpinionMaterials(
        items=(make_selection("A", bottom=(bad,)), make_selection("B")),
        notes=(),
    )
    text = build_opinion_input(materials)
    first, second = text.split("\n\n")

    assert "나쁜 항목(가장 나쁜 것부터):\n- 나쁜 소재: CTR 0.10%" in first
    assert "나쁜 항목" not in second


# OPINION_SCHEMA의 모든 object가 additionalProperties false이고 required가 전체 키인지 재귀로 확인
def test_opinion_schema_is_strict():
    objects = []

    def walk(schema):
        if schema["type"] == "object":
            objects.append(schema)

            for child in schema["properties"].values():
                walk(child)

        if "items" in schema:
            walk(schema["items"])

    walk(OPINION_SCHEMA)

    assert len(objects) == 2
    for schema in objects:
        assert schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])


# index 역순·공백 낀 줄을 넣으면 index 오름차순, 줄은 strip되어 나온다
def test_parse_opinion_valid():
    data = {
        "opinions": [
            {"table_index": 1, "lines": ["  b1 ", "b2"]},
            {"table_index": 0, "lines": ["a1", " a2 "]},
        ],
    }
    result = parse_opinion(data, make_materials())

    assert [o.table_index for o in result.opinions] == [0, 1]
    assert result.opinions[0].lines == ("a1", "a2")
    assert result.opinions[1].lines == ("b1", "b2")


# table_index 5(표 2개)를 넣으면 "없는 index예요" ValueError
def test_parse_opinion_rejects_unknown_index():
    data = valid_data()
    data["opinions"][1]["table_index"] = 5

    with pytest.raises(ValueError, match=r"opinions\[1\]\.table_index: 없는 index예요"):
        parse_opinion(data, make_materials())


# table_index 0을 두 번 넣으면 "같은 index가 두 번 있어요" ValueError
def test_parse_opinion_rejects_duplicate_index():
    data = valid_data()
    data["opinions"][1]["table_index"] = 0

    with pytest.raises(ValueError, match="같은 index가 두 번 있어요"):
        parse_opinion(data, make_materials())


# 표 2개인데 0만 넣으면 "빠진 index가 있어요" ValueError
def test_parse_opinion_rejects_missing_index():
    data = valid_data()
    data["opinions"] = data["opinions"][:1]

    with pytest.raises(ValueError, match="opinions: 빠진 index가 있어요"):
        parse_opinion(data, make_materials())


# 의견 1줄·4줄·빈 줄·201자, 모르는 키, 예전 note_summaries 키, bool index는 각각 ValueError
def test_parse_opinion_rejects_bad_lines():
    def fails(change, message):
        data = valid_data()
        change(data)

        with pytest.raises(ValueError, match=message):
            parse_opinion(data, make_materials())

    fails(lambda d: d["opinions"][0].update(lines=["하나"]), r"opinions\[0\]\.lines")
    fails(lambda d: d["opinions"][0].update(lines=list("abcd")), r"opinions\[0\]\.lines")
    fails(lambda d: d["opinions"][0].update(lines=["하나", "  "]), "빈 줄")
    fails(
        lambda d: d["opinions"][0].update(lines=["하나", "가" * (MAX_LINE_CHARS + 1)]),
        "200자를 넘어요",
    )
    fails(lambda d: d["opinions"][0].update(extra=1), "모르는 키")
    fails(lambda d: d["opinions"][0].update(table_index=True), "정수여야 해요")
    fails(lambda d: d.update(note_summaries=[]), "모르는 키 note_summaries")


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


def install_fake(monkeypatch, answers):
    """opinion.py가 만드는 OpenAI 클라이언트를 가짜로 바꿔 끼운다."""
    client = FakeClient(answers)
    monkeypatch.setattr("aid.report.opinion.OpenAI", lambda: client)

    return client


# 재료가 없으면 GPT를 한 번도 부르지 않고 빈 OpinionResult를 돌려주는지 확인
def test_generate_opinions_skips_call_without_material(monkeypatch):
    client = install_fake(monkeypatch, [])

    result = generate_opinions(OpinionMaterials(items=(), notes=()))

    assert result == OpinionResult(())
    assert client.requests == []


# 표는 없고 의견 칸만 있으면 GPT를 한 번도 부르지 않고 빈 OpinionResult를 돌려주는지 확인
def test_generate_opinions_skips_call_with_only_notes(monkeypatch):
    client = install_fake(monkeypatch, [])

    result = generate_opinions(make_materials(tables=0, notes=1))

    assert result == OpinionResult(())
    assert client.requests == []


# 표 1개에 올바른 JSON 답이 오면 OpinionResult를 돌려주고 GPT를 1번만 부르는지 확인
def test_generate_opinions_returns_result(monkeypatch):
    answer = {
        "opinions": [{"table_index": 0, "lines": ["하나", "둘"]}],
    }
    client = install_fake(monkeypatch, [answer])

    result = generate_opinions(make_materials(tables=1, notes=1))

    assert isinstance(result, OpinionResult)
    assert result.opinions[0].lines == ("하나", "둘")
    assert len(client.requests) == 1


# 모델·reasoning·지시문·입력 글·strict 스키마·store가 정해진 대로 나가는지 확인
def test_generate_opinions_request_options(monkeypatch):
    answer = {
        "opinions": [{"table_index": 0, "lines": ["하나", "둘"]}],
    }
    client = install_fake(monkeypatch, [answer])
    materials = make_materials(tables=1, notes=1)

    generate_opinions(materials)

    request = client.requests[0]
    assert request["model"] == OPINION_MODEL == "gpt-6-luna"
    assert request["reasoning"] == {"effort": OPINION_REASONING}
    assert OPINION_REASONING == "low"
    assert request["instructions"] == OPINION_PROMPT
    assert request["input"] == (
        "아래 재료로 참고 의견을 만들어.\n\n"
        + build_opinion_input(materials)
    )
    assert request["text"]["format"]["type"] == "json_schema"
    assert request["text"]["format"]["name"] == "opinion"
    assert request["text"]["format"]["strict"] is True
    assert request["text"]["format"]["schema"] == OPINION_SCHEMA
    assert request["store"] is False


# GPT 호출이 OpenAIError(하위 예외)로 실패하면 None을 돌려주고 재요청하지 않는지 확인
def test_generate_opinions_none_on_openai_error(monkeypatch):
    client = install_fake(monkeypatch, [OpenAIError("fail")])

    assert generate_opinions(make_materials(tables=1, notes=1)) is None
    assert len(client.requests) == 1


# 답이 JSON이 아니면 None을 돌려주고 재요청하지 않는지 확인
def test_generate_opinions_none_on_invalid_json(monkeypatch):
    client = install_fake(monkeypatch, ["not json"])

    assert generate_opinions(make_materials(tables=1, notes=1)) is None
    assert len(client.requests) == 1


# 표가 2개인데 index 0만 있는 답이면 검사에서 걸려 None을 돌려주고 재요청하지 않는지 확인
def test_generate_opinions_none_on_invalid_result(monkeypatch):
    answer = {
        "opinions": [{"table_index": 0, "lines": ["하나", "둘"]}],
    }
    client = install_fake(monkeypatch, [answer])

    assert generate_opinions(make_materials(tables=2, notes=1)) is None
    assert len(client.requests) == 1


def make_base_payload():
    """attach_opinions 테스트용 최소 payload를 만든다."""

    return {"version": 1, "counts": {"diagnosed": 1, "noMatch": 0, "skipped": 0}, "cards": []}


def make_ok_result():
    """표 1개에 맞는 OpinionResult를 만든다."""

    return OpinionResult(opinions=(TableOpinion(0, ("의견1", "의견2")),))


# 표 1·칸 1과 결과를 넣으면 aiOpinion·managerNote(제목·원문만)가 ok로 채워지고 counts.aiOpinion이 1인지 확인
def test_attach_opinions_ok():
    result = attach_opinions(
        make_base_payload(), make_materials(tables=1, notes=1), make_ok_result()
    )

    assert result["aiOpinion"] == {
        "status": "ok",
        "items": [
            {
                "tableTitle": "표0",
                "periodLabel": "12월 1주",
                "basis": "CTR 기준 항목 2개 전부",
                "lines": ["의견1", "의견2"],
            }
        ],
    }
    assert result["managerNote"] == {
        "status": "ok",
        "notes": [{"title": "칸0", "original": "글0"}],
    }
    assert result["counts"]["aiOpinion"] == 1
    assert list(result)[-2:] == ["aiOpinion", "managerNote"]


# 재료가 없고 결과가 빈 값이면 두 구역 모두 none이고 목록이 비며 counts.aiOpinion이 0인지 확인
def test_attach_opinions_none_without_material():
    result = attach_opinions(
        make_base_payload(), make_materials(tables=0, notes=0), OpinionResult(())
    )

    assert result["aiOpinion"] == {"status": "none", "items": []}
    assert result["managerNote"] == {"status": "none", "notes": []}
    assert result["counts"]["aiOpinion"] == 0


# 표 재료가 있는데 결과가 None이면 aiOpinion은 failed, managerNote는 ok로 원문이 그대로 남는지 확인
def test_attach_opinions_failed_keeps_original():
    result = attach_opinions(make_base_payload(), make_materials(tables=1, notes=1), None)

    assert result["aiOpinion"] == {"status": "failed", "items": []}
    assert result["managerNote"] == {
        "status": "ok",
        "notes": [{"title": "칸0", "original": "글0"}],
    }
    assert result["counts"]["aiOpinion"] == 0


# 표 없이 의견 칸만 있고 결과가 None이어도 aiOpinion은 none, managerNote는 제목·원문만 ok(summary 키 없음)인지 확인
def test_attach_opinions_notes_without_gpt():
    result = attach_opinions(make_base_payload(), make_materials(tables=0, notes=1), None)

    assert result["aiOpinion"] == {"status": "none", "items": []}
    assert result["managerNote"]["status"] == "ok"
    assert result["managerNote"]["notes"] == [{"title": "칸0", "original": "글0"}]
    assert "summary" not in result["managerNote"]["notes"][0]


# 호출한 뒤에도 원래 payload에는 aiOpinion 키가 없고 counts가 그대로인지 확인
def test_attach_opinions_does_not_modify_input():
    payload = make_base_payload()

    attach_opinions(payload, make_materials(tables=1, notes=1), make_ok_result())

    assert "aiOpinion" not in payload
    assert "managerNote" not in payload
    assert payload["counts"] == {"diagnosed": 1, "noMatch": 0, "skipped": 0}


# json으로 바꿨다 되돌려도 같은 값이라 tuple이 섞여 있지 않은지 확인
def test_attach_opinions_json_roundtrip():
    result = attach_opinions(
        make_base_payload(), make_materials(tables=1, notes=1), make_ok_result()
    )

    assert json.loads(json.dumps(result, ensure_ascii=False)) == result
