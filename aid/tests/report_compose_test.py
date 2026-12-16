import pytest

from aid.engine.metrics import OPTIONAL_METRICS, REQUIRED_METRICS
from aid.report.compose import (
    _STYLES,
    REWARD_NOTICE,
    build_summary,
    diagnose_units,
    format_row_values,
)
from aid.report.compute import MetricRow, UnitMetrics, UnitSkipped
from aid.report.schema import ReportMap

# format_row_values의 표시 방식·자릿수 늘리기와, diagnose_units·build_summary의 진단 분리·요약 텍스트를 확인하는 테스트 파일.

UP = "↑ 상승"
DOWN = "↓ 하락"
NONE = "미포함"


# 테스트용 가짜 패턴 (pattern_engine_test.py의 make_pattern과 같은 모양)
def make_pattern(pattern_id, required):
    optional = {m: NONE for m in OPTIONAL_METRICS}
    return {
        "pattern_id": pattern_id,
        "required_directions": dict(zip(REQUIRED_METRICS, required)),
        "optional_directions": optional,
        "selected_metric_count": 0,
        "diagnosis": "테스트 진단",
        "insight": "테스트 인사이트",
        "recommended_action": "테스트 실행 업무",
        "validation_metric": "테스트 검증 지표",
    }


PATTERNS = [make_pattern("T-1", [UP, UP, DOWN, DOWN, UP, DOWN])]
MATCH_DIRECTIONS = dict(zip(REQUIRED_METRICS, [UP, UP, DOWN, DOWN, UP, DOWN]))
NO_MATCH_DIRECTIONS = dict(zip(REQUIRED_METRICS, [DOWN] * 6))

MATCH_SPEC = list(zip(REQUIRED_METRICS, ["up", "up", "down", "down", "up", "down"]))
NO_MATCH_SPEC = [(m, "down") for m in REQUIRED_METRICS]


# 지표 한 줄을 만드는 테스트 도우미
def make_row(label, direction, included=True):
    return MetricRow(label, 1.0, 2.0, direction, True, included)


# 지표 이름·방향 목록으로 줄 묶음을 만드는 테스트 도우미
def make_rows(spec):
    return [make_row(label, direction) for label, direction in spec]


# 지표 표 하나(비교 단위)를 만드는 테스트 도우미
def make_unit(
    name, directions, rows, prev="4/21~4/27", curr="4/28~5/4"
):
    return UnitMetrics(
        name, "total", "시트", "표", prev, curr, None, tuple(rows), directions, ()
    )


# 진단하지 못한 단위를 만드는 테스트 도우미
def make_skipped(name, reason):
    return UnitSkipped(name, "media", "시트", "표", reason)


# 표 위치 지도가 비어 있는 ReportMap을 만드는 테스트 도우미
def make_map(report_type="performance"):
    return ReportMap(report_type, None, (), (), (), (), ())


# 표시 방식이 엔진 지표 11개와 정확히 같은지 확인
def test_format_styles_cover_all_metrics():
    engine = REQUIRED_METRICS + OPTIONAL_METRICS

    assert len(engine) == 11
    assert set(_STYLES) == set(engine)


# 노출수를 천 단위 콤마 정수로 표시하는지 확인
def test_format_count_with_comma():
    assert format_row_values("노출수", 9235964, 10453297, "up") == (
        "9,235,964",
        "10,453,297",
    )


# 소수가 있는 매체비를 원 단위로 반올림하는지 확인
def test_format_cost_rounds_to_won():
    assert format_row_values("매체비", 10512083.6, 10243731.2, "down") == (
        "10,512,084",
        "10,243,731",
    )


# CTR 비율을 % 소수 2자리로 표시하는지 확인
def test_format_ctr_as_percent():
    assert format_row_values("CTR", 0.001885, 0.002110, "up") == ("0.19%", "0.21%")


# CPC를 소수 없이 표시하는지 확인
def test_format_unit_cost_integer():
    assert format_row_values("CPC", 603.7, 464.2, "down") == ("604", "464")


# 빈도를 소수 2자리로 표시하는지 확인
def test_format_frequency_two_decimals():
    assert format_row_values("빈도", 1.234, 1.5, "up") == ("1.23", "1.50")


# 반올림하면 같아 보이는데 방향이 있으면 소수 1자리를 늘리는지 확인
def test_format_expands_when_looks_same():
    assert format_row_values("CPC", 532.4, 532.1, "down") == ("532.4", "532.1")


# CTR이 여러 자리를 늘려야 구분될 때 구분될 때까지 늘리는지 확인
def test_format_expands_ctr_multiple_digits():
    assert format_row_values("CTR", 0.0123451, 0.0123459, "up") == (
        "1.2345%",
        "1.2346%",
    )


# 기본+4자리까지 늘려도 같으면 멈추고 반환하는지 확인
def test_format_expand_stops_at_limit():
    assert format_row_values("CPC", 100.0000001, 100.0000002, "up") == (
        "100.0000",
        "100.0000",
    )


# 방향이 same이면 자릿수를 늘리지 않는지 확인
def test_format_same_direction_not_expanded():
    assert format_row_values("CPA", 5000.4, 5000.1, "same") == ("5,000", "5,000")


# 값이 없으면 "-"로 표시하는지 확인
def test_format_none_as_dash():
    assert format_row_values("CPA", None, 27240.0, "down") == ("-", "27,240")


# 모르는 지표 이름이면 ValueError인지 확인
def test_format_unknown_label_raises():
    with pytest.raises(ValueError):
        format_row_values("ROAS", 1, 2, "up")


# 진단 가능한 단위는 결과로, 진단 못한 단위는 따로 나누고 순서를 지키는지 확인
def test_diagnose_units_splits_results():
    matched_unit = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC))
    skipped_unit = make_skipped("카카오", "비교할 값이 없어요")
    no_match_unit = make_unit("네이버", NO_MATCH_DIRECTIONS, make_rows(NO_MATCH_SPEC))

    results, skipped = diagnose_units(
        [matched_unit, skipped_unit, no_match_unit], PATTERNS
    )

    assert [r.status for r in results] == ["matched", "no_match"]
    assert [r.metrics for r in results] == [matched_unit, no_match_unit]
    assert results[0].pattern["pattern_id"] == "T-1"
    assert results[1].pattern is None
    assert skipped == [skipped_unit]


# 필수 지표가 빠진 단위가 들어오면 ValueError인지 확인
def test_diagnose_units_insufficient_raises():
    directions = dict(MATCH_DIRECTIONS)
    del directions["CPM"]
    unit = make_unit("전체", directions, make_rows(MATCH_SPEC))

    with pytest.raises(ValueError):
        diagnose_units([unit], PATTERNS)


# 진단·패턴표에 없음·진단 못함이 모두 있을 때 요약 텍스트 전체 형식 확인
def test_build_summary_full():
    results, skipped = diagnose_units(
        [
            make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC)),
            make_unit("네이버", NO_MATCH_DIRECTIONS, make_rows(NO_MATCH_SPEC)),
            make_skipped("카카오", "비교할 값이 없어요"),
        ],
        PATTERNS,
    )

    summary = build_summary("5월_보고서.xlsx", make_map(), results, skipped)

    assert summary == (
        "[보고서 분석 결과] 5월_보고서.xlsx\n"
        "비교 기간: 4/21~4/27 vs 4/28~5/4\n"
        "패턴 진단 1건\n"
        "- 전체: 패턴 T-1 · 테스트 진단\n"
        "  노출수 상승, 클릭수 상승, CPC 하락, 매체비 하락, CTR 상승, CPM 하락\n"
        "패턴표에 없는 조합 1건\n"
        "- 네이버\n"
        "  노출수 하락, 클릭수 하락, CPC 하락, 매체비 하락, CTR 하락, CPM 하락\n"
        "진단하지 못함 1건\n"
        "- 카카오: 비교할 값이 없어요"
    )


# 단위마다 기간이 다르면 비교 기간 줄 없이 단위 줄에 기간을 붙이는지 확인
def test_build_summary_period_per_unit():
    results, skipped = diagnose_units(
        [
            make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), "4/14", "4/21"),
            make_unit("네이버", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), "4/21", "4/28"),
        ],
        PATTERNS,
    )

    summary = build_summary("5월_보고서.xlsx", make_map(), results, skipped)

    direction_line = "  노출수 상승, 클릭수 상승, CPC 하락, 매체비 하락, CTR 상승, CPM 하락"
    assert summary == (
        "[보고서 분석 결과] 5월_보고서.xlsx\n"
        "패턴 진단 2건\n"
        "- 전체: 패턴 T-1 · 테스트 진단 (4/14 vs 4/21)\n"
        f"{direction_line}\n"
        "- 네이버: 패턴 T-1 · 테스트 진단 (4/21 vs 4/28)\n"
        f"{direction_line}"
    )


# included가 False인 지표는 방향 줄에서 빠지는지 확인
def test_build_summary_skips_excluded_rows():
    rows = make_rows(MATCH_SPEC) + [make_row("전환수", "up", included=False)]
    results, skipped = diagnose_units(
        [make_unit("전체", MATCH_DIRECTIONS, rows)], PATTERNS
    )

    summary = build_summary("5월_보고서.xlsx", make_map(), results, skipped)

    assert summary == (
        "[보고서 분석 결과] 5월_보고서.xlsx\n"
        "비교 기간: 4/21~4/27 vs 4/28~5/4\n"
        "패턴 진단 1건\n"
        "- 전체: 패턴 T-1 · 테스트 진단\n"
        "  노출수 상승, 클릭수 상승, CPC 하락, 매체비 하락, CTR 상승, CPM 하락"
    )
    assert "전환수" not in summary


# 리워드형이면 마지막 줄에 리워드 안내가 붙는지 확인
def test_build_summary_reward_notice():
    results, skipped = diagnose_units(
        [make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC))], PATTERNS
    )

    summary = build_summary("5월_보고서.xlsx", make_map("reward"), results, skipped)

    assert summary.split("\n")[-1] == "안내: " + REWARD_NOTICE


# 모두 진단하지 못했으면 비교 기간 줄과 진단 구역 없이 진단 못함만 나오는지 확인
def test_build_summary_only_skipped():
    skipped = [
        make_skipped("카카오", "비교할 값이 없어요"),
        make_skipped("구글", "기간을 못 찾았어요"),
    ]

    summary = build_summary("5월_보고서.xlsx", make_map(), [], skipped)

    assert summary == (
        "[보고서 분석 결과] 5월_보고서.xlsx\n"
        "진단하지 못함 2건\n"
        "- 카카오: 비교할 값이 없어요\n"
        "- 구글: 기간을 못 찾았어요"
    )
