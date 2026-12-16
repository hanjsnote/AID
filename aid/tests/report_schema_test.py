from dataclasses import fields, is_dataclass
from typing import get_args, get_origin, get_type_hints

import pytest

from aid.report.schema import (
    COST_VAT,
    GRANULARITIES,
    LEVELS,
    RAW_METRICS,
    REPORT_MAP_SCHEMA,
    REPORT_TYPES,
    ROLES,
    IgnoredBlock,
    ItemTable,
    NoteRange,
    PairTable,
    PairUnit,
    ReportMap,
    RowMetricTable,
    RowMetricUnit,
    SeriesTable,
    parse_report_map,
)

# ReportMap의 dict → dataclass 변환·형식 검사와 JSON 스키마를 확인하는 테스트.


def make_columns(**mapped):
    """지표 6개 키를 모두 가진 열 매핑을 만든다. 지정하지 않은 지표는 None."""

    return {metric: mapped.get(metric) for metric in RAW_METRICS}


def make_valid_map():
    """올바른 ReportMap 입력 dict를 매번 새로 만든다."""

    return {
        "report_type": "performance",
        "report_title": "주간 광고 보고서",
        "pair_tables": [
            {
                "sheet": "요약",
                "title": "매체별 주간 비교",
                "role": "main",
                "cost_vat": "excluded",
                "prev_label": "전주",
                "curr_label": "이번 주",
                "prev_columns": make_columns(impressions="C", clicks="D", cost="E"),
                "curr_columns": make_columns(impressions="H", clicks="I", cost="J"),
                "units": [
                    {"name": "합계", "level": "total", "prev_row": 5, "curr_row": 6},
                    {"name": "매체A", "level": "media", "prev_row": 8, "curr_row": 9},
                ],
            }
        ],
        "series_tables": [
            {
                "sheet": "일별",
                "title": "매체A 일별",
                "cost_vat": "included",
                "granularity": "day",
                "date_column": "B",
                "first_row": 4,
                "last_row": 17,
                "unit_name": "매체A",
                "level": "media",
                "columns": make_columns(clicks="D", conversions="F"),
            }
        ],
        "item_tables": [
            {
                "sheet": "소재",
                "title": "소재별 성과",
                "period_label": "이번 주",
                "item_column": "B",
                "first_row": 3,
                "last_row": 3,
                "columns": make_columns(reach="AA", landing_page_views="ABC"),
            }
        ],
        "notes": [
            {
                "sheet": "요약",
                "title": "담당자 의견",
                "column": "B",
                "first_row": 20,
                "last_row": 24,
            }
        ],
        "ignored": [{"sheet": "설정", "title": "내부 메모"}],
        "row_metric_tables": [
            {
                "sheet": "지표형",
                "title": "매체별 지표 비교",
                "role": "check",
                "cost_vat": "unknown",
                "prev_label": "전주",
                "curr_label": "이번 주",
                "prev_column": "C",
                "curr_column": "D",
                "units": [
                    {
                        "name": "매체A",
                        "level": "media",
                        "rows": make_columns(impressions=5, clicks=6, cost=7),
                    }
                ],
            }
        ],
    }


def assert_rejected(data):
    """입력이 ValueError로 거절되는지 확인하고 메시지를 돌려준다."""

    with pytest.raises(ValueError) as error:
        parse_report_map(data)

    return str(error.value)


# 두 기간 표를 dataclass로 바꾸고 null 지표는 열 매핑에서 빠지는지 확인
def test_parse_report_map_pair_table():
    data = make_valid_map()
    data["pair_tables"][0]["units"][1]["name"] = " 매체A "
    data["pair_tables"][0]["prev_label"] = ""
    data["pair_tables"][0]["curr_label"] = "  "

    table = parse_report_map(data).pair_tables[0]

    assert table == PairTable(
        sheet="요약",
        title="매체별 주간 비교",
        role="main",
        cost_vat="excluded",
        prev_label=None,
        curr_label=None,
        prev_columns={"impressions": "C", "clicks": "D", "cost": "E"},
        curr_columns={"impressions": "H", "clicks": "I", "cost": "J"},
        units=(
            PairUnit(name="합계", level="total", prev_row=5, curr_row=6),
            PairUnit(name="매체A", level="media", prev_row=8, curr_row=9),
        ),
    )
    assert isinstance(table.units, tuple)
    assert "conversions" not in table.prev_columns


# 날짜별·항목·의견·제외 블록이 그대로 바뀌는지 확인
def test_parse_report_map_other_tables():
    data = make_valid_map()
    data["report_title"] = ""
    data["series_tables"][0]["unit_name"] = " 매체A "
    data["item_tables"][0]["period_label"] = "  "

    report = parse_report_map(data)

    assert report.report_type == "performance"
    assert report.report_title is None
    assert report.series_tables == (
        SeriesTable(
            sheet="일별",
            title="매체A 일별",
            cost_vat="included",
            granularity="day",
            date_column="B",
            first_row=4,
            last_row=17,
            unit_name="매체A",
            level="media",
            columns={"clicks": "D", "conversions": "F"},
        ),
    )
    assert report.item_tables == (
        ItemTable(
            sheet="소재",
            title="소재별 성과",
            period_label=None,
            item_column="B",
            first_row=3,
            last_row=3,
            columns={"reach": "AA", "landing_page_views": "ABC"},
        ),
    )
    assert report.notes == (
        NoteRange(
            sheet="요약", title="담당자 의견", column="B", first_row=20, last_row=24
        ),
    )
    assert report.ignored == (IgnoredBlock(sheet="설정", title="내부 메모"),)


# 목록 5개가 모두 비어도 정상인지 확인
def test_parse_report_map_empty_lists():
    data = make_valid_map()
    names = ("pair_tables", "series_tables", "item_tables", "notes", "ignored")
    for name in names:
        data[name] = []

    report = parse_report_map(data)

    assert isinstance(report, ReportMap)
    for name in names:
        assert getattr(report, name) == ()


# 최상위가 객체가 아니면 거절하는지 확인
def test_parse_report_map_not_object():
    for value in (None, [], "x"):
        assert_rejected(value)


# 필수 키가 빠지면 위치를 알려 주며 거절하는지 확인
def test_parse_report_map_missing_key():
    data = make_valid_map()
    del data["pair_tables"][0]["units"]

    assert "pair_tables[0]" in assert_rejected(data)


# 모르는 키가 있으면 거절하는지 확인
def test_parse_report_map_unknown_key():
    data = make_valid_map()
    data["pair_tables"][0]["units"][0]["extra"] = 1

    assert_rejected(data)


# 허용하지 않는 값이면 거절하는지 확인
def test_parse_report_map_invalid_enum():
    data = make_valid_map()
    data["pair_tables"][0]["role"] = "sub"
    assert_rejected(data)

    data = make_valid_map()
    data["series_tables"][0]["granularity"] = "year"
    assert_rejected(data)

    data = make_valid_map()
    data["report_type"] = ""
    assert_rejected(data)


# 열 문자가 대문자 1~3자가 아니면 거절하는지 확인
def test_parse_report_map_invalid_column_letter():
    for letter in ("c", "C1", "", "ABCD"):
        data = make_valid_map()
        data["pair_tables"][0]["curr_columns"]["clicks"] = letter
        assert_rejected(data)


# 행 번호가 1 이상 정수가 아니면 거절하는지 확인
def test_parse_report_map_invalid_row():
    for row in (0, -1, True, "3", 1.5):
        data = make_valid_map()
        data["pair_tables"][0]["units"][1]["prev_row"] = row
        assert "pair_tables[0].units[1].prev_row" in assert_rejected(data)


# 시작 행이 끝 행보다 크면 거절하는지 확인
def test_parse_report_map_first_row_after_last_row():
    data = make_valid_map()
    data["series_tables"][0]["first_row"] = 20
    data["series_tables"][0]["last_row"] = 10

    assert_rejected(data)


# 열 매핑이 전부 null이면 거절하는지 확인
def test_parse_report_map_no_mapped_metric():
    data = make_valid_map()
    data["pair_tables"][0]["curr_columns"] = make_columns()

    assert_rejected(data)


# 두 기간 표에 단위가 없으면 거절하는지 확인
def test_parse_report_map_empty_units():
    data = make_valid_map()
    data["pair_tables"][0]["units"] = []

    assert_rejected(data)


# 이름이 공백뿐이면 거절하는지 확인
def test_parse_report_map_blank_name():
    data = make_valid_map()
    data["pair_tables"][0]["units"][0]["name"] = "  "

    assert_rejected(data)


# 지표가 행인 표를 dataclass로 바꾸고 null 지표는 rows에서 빠지는지 확인
def test_parse_report_map_row_metric_table():
    table = parse_report_map(make_valid_map()).row_metric_tables[0]

    assert table == RowMetricTable(
        sheet="지표형",
        title="매체별 지표 비교",
        role="check",
        cost_vat="unknown",
        prev_label="전주",
        curr_label="이번 주",
        prev_column="C",
        curr_column="D",
        units=(
            RowMetricUnit(
                name="매체A",
                level="media",
                rows={"impressions": 5, "clicks": 6, "cost": 7},
            ),
        ),
    )
    assert isinstance(table.units, tuple)
    assert "conversions" not in table.units[0].rows


# 지표가 행인 표에 단위가 없으면 거절하는지 확인
def test_parse_report_map_row_metric_empty_units():
    data = make_valid_map()
    data["row_metric_tables"][0]["units"] = []

    assert_rejected(data)


# 단위의 지표 행이 전부 null이면 거절하는지 확인
def test_parse_report_map_row_metric_no_rows():
    data = make_valid_map()
    data["row_metric_tables"][0]["units"][0]["rows"] = make_columns()

    assert_rejected(data)


# 지표 행 번호가 1 이상 정수가 아니면 거절하는지 확인
def test_parse_report_map_row_metric_invalid_row_value():
    for row in (0, True, "5"):
        data = make_valid_map()
        data["row_metric_tables"][0]["units"][0]["rows"]["impressions"] = row
        assert "row_metric_tables[0].units[0].rows.impressions" in assert_rejected(
            data
        )


# 두 기간 열이 같으면 거절하는지 확인
def test_parse_report_map_row_metric_same_column():
    data = make_valid_map()
    data["row_metric_tables"][0]["prev_column"] = "C"
    data["row_metric_tables"][0]["curr_column"] = "C"

    assert "두 기간이 같은 칸" in assert_rejected(data)


# 서로 다른 지표가 같은 행이면 거절하는지 확인
def test_parse_report_map_row_metric_duplicate_row():
    data = make_valid_map()
    data["row_metric_tables"][0]["units"][0]["rows"] = make_columns(
        impressions=5, clicks=5
    )

    assert "서로 다른 지표가 같은 칸" in assert_rejected(data)


# 지표가 행인 표를 두 기간 표로 잘못 넣은 매핑을 거절하는지 확인
def test_parse_report_map_pair_duplicate_column():
    data = make_valid_map()
    data["pair_tables"][0]["prev_columns"] = make_columns(
        impressions="C", clicks="C", cost="C"
    )

    assert "서로 다른 지표가 같은 칸" in assert_rejected(data)


# 일별 표에서 두 지표가 같은 열이면 거절하는지 확인
def test_parse_report_map_series_duplicate_column():
    data = make_valid_map()
    data["series_tables"][0]["columns"] = make_columns(impressions="D", clicks="D")

    assert "서로 다른 지표가 같은 칸" in assert_rejected(data)


# 항목 표에서 두 지표가 같은 열이면 거절하는지 확인
def test_parse_report_map_item_duplicate_column():
    data = make_valid_map()
    data["item_tables"][0]["columns"] = make_columns(impressions="G", clicks="G")

    assert "서로 다른 지표가 같은 칸" in assert_rejected(data)


# 두 기간이 같은 칸을 가리키면 거절하는지 확인
def test_parse_report_map_pair_same_cell():
    data = make_valid_map()
    table = data["pair_tables"][0]
    table["units"][0]["curr_row"] = table["units"][0]["prev_row"]
    table["curr_columns"] = dict(table["prev_columns"])

    assert "두 기간이 같은 칸" in assert_rejected(data)


# 같은 행에 전주 열·이번 주 열이 있는 표는 정상인지 확인
def test_parse_report_map_pair_side_by_side_ok():
    data = make_valid_map()
    table = data["pair_tables"][0]
    table["prev_columns"] = make_columns(impressions="C", clicks="D")
    table["curr_columns"] = make_columns(impressions="E", clicks="F")
    for unit in table["units"]:
        unit["curr_row"] = unit["prev_row"]

    parsed = parse_report_map(data).pair_tables[0]

    assert parsed.prev_columns == {"impressions": "C", "clicks": "D"}
    assert parsed.curr_columns == {"impressions": "E", "clicks": "F"}
    assert parsed.units[0].prev_row == parsed.units[0].curr_row == 5


def assert_fields_match(schema, cls):
    """객체 스키마의 키가 dataclass 필드와 같은지 안쪽까지 확인한다."""

    assert set(schema["properties"]) == {field.name for field in fields(cls)}

    for name, hint in get_type_hints(cls).items():
        child = schema["properties"][name]
        if get_origin(hint) is dict:
            assert set(child["properties"]) == set(RAW_METRICS)
        elif get_origin(hint) is tuple:
            item = get_args(hint)[0]
            assert is_dataclass(item)
            assert_fields_match(child["items"], item)


# JSON 스키마의 필드 이름이 dataclass 필드와 같은지 확인
def test_schema_matches_dataclass_fields():
    assert_fields_match(REPORT_MAP_SCHEMA, ReportMap)


def walk_schema(schema, name=""):
    """스키마 안의 모든 하위 스키마를 (필드 이름, 스키마)로 하나씩 돌려준다."""

    yield name, schema

    for key, child in schema.get("properties", {}).items():
        yield from walk_schema(child, key)

    if "items" in schema:
        yield from walk_schema(schema["items"], name)


# 스키마의 enum이 상수와 같은지 확인
def test_schema_enums_match_constants():
    expected = {
        "report_type": REPORT_TYPES,
        "role": ROLES,
        "cost_vat": COST_VAT,
        "level": LEVELS,
        "granularity": GRANULARITIES,
    }
    found = set()

    for name, schema in walk_schema(REPORT_MAP_SCHEMA):
        if "enum" in schema:
            assert schema["enum"] == list(expected[name])
            found.add(name)

    assert found == set(expected)


# 모든 객체가 strict 모드 조건을 지키는지 확인
def test_schema_is_strict():
    objects = [
        schema
        for _, schema in walk_schema(REPORT_MAP_SCHEMA)
        if schema["type"] == "object"
    ]

    assert objects
    for schema in objects:
        assert schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])
