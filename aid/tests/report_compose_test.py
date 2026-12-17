import json

import pytest

from aid.engine.chat_flow import NO_MATCH_MESSAGE
from aid.engine.metrics import OPTIONAL_METRICS, REQUIRED_METRICS
from aid.report.compose import (
    _STYLES,
    REFERENCE_NOTICE,
    REWARD_NOTICE,
    UnitResult,
    build_payload,
    build_summary,
    diagnose_units,
    format_row_values,
    recordable_flags,
    with_recorded,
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
    name,
    directions,
    rows,
    prev="4/21~4/27",
    curr="4/28~5/4",
    *,
    level="total",
    sheet="시트",
    table_title="표",
    verification="none",
):
    return UnitMetrics(
        name,
        level,
        sheet,
        table_title,
        prev,
        curr,
        None,
        tuple(rows),
        directions,
        (),
        verification,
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


# 결과 한 건(UnitResult)을 만드는 테스트 도우미: matched면 가짜 패턴, 아니면 패턴 없음
def make_result(unit, matched=True):
    if matched:
        return UnitResult(unit, "matched", PATTERNS[0])
    return UnitResult(unit, "no_match", None)


# 매칭된 단위가 패턴 문구·진단 번호·추가 가능 표시·표시 문자열을 담은 카드가 되는지 확인
def test_build_payload_matched_card():
    rows = [
        MetricRow("CTR", 0.001885, 0.002110, "up", True, True)
        if row.label == "CTR"
        else row
        for row in make_rows(MATCH_SPEC)
    ]
    unit = make_unit("전체", MATCH_DIRECTIONS, rows)

    payload = build_payload("a.xlsx", make_map(), [make_result(unit)], [], [7])
    card = payload["cards"][0]
    ctr = next(row for row in card["rows"] if row["label"] == "CTR")

    assert card["kind"] == "diagnosed"
    assert card["diagnosisId"] == 7
    assert card["recordable"] is True
    assert REFERENCE_NOTICE not in card["notices"]
    assert card["patternId"] == "T-1"
    assert card["pattern"] == {
        "diagnosisType": "테스트 진단",
        "insight": "테스트 인사이트",
        "recommendedAction": "테스트 실행 업무",
        "validationMetric": "테스트 검증 지표",
    }
    assert card["message"] is None
    assert ctr["prevText"] == "0.19%"
    assert ctr["currText"] == "0.21%"


# 패턴표에 없는 단위가 안내 문구만 있는 카드가 되는지 확인
def test_build_payload_no_match_card():
    unit = make_unit("전체", NO_MATCH_DIRECTIONS, make_rows(NO_MATCH_SPEC))

    payload = build_payload(
        "a.xlsx", make_map(), [make_result(unit, matched=False)], [], [None]
    )
    card = payload["cards"][0]

    assert card["kind"] == "noMatch"
    assert card["diagnosisId"] is None
    assert card["patternId"] is None
    assert card["pattern"] is None
    assert card["message"] == NO_MATCH_MESSAGE


# 전체 카드가 맨 앞으로 오고(참고용이라 번호 없음) 매체 카드 번호는 원래 단위를 따라가는지 확인
def test_build_payload_total_first():
    media = make_unit("매체A", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), level="media")
    total = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), level="total")

    payload = build_payload(
        "a.xlsx", make_map(), [make_result(media), make_result(total)], [], [1, None]
    )
    cards = payload["cards"]

    assert (cards[0]["unitName"], cards[0]["diagnosisId"]) == ("전체", None)
    assert (cards[1]["unitName"], cards[1]["diagnosisId"]) == ("매체A", 1)
    assert cards[0]["recordable"] is False
    assert cards[1]["recordable"] is True


# 근거 문장이 검증 결과와 합산 단위(빈 시트)에 맞게 만들어지는지 확인
def test_build_payload_evidence_text():
    rows = make_rows(MATCH_SPEC)
    units = [
        make_unit("A", MATCH_DIRECTIONS, rows, sheet="Weekly", table_title="매체별", verification="match"),
        make_unit("B", MATCH_DIRECTIONS, rows, sheet="Weekly", table_title="매체별", verification="mismatch"),
        make_unit("C", MATCH_DIRECTIONS, rows, sheet="", table_title="매체 2개 합산", verification="none"),
    ]

    payload = build_payload(
        "a.xlsx", make_map(), [make_result(u) for u in units], [], [1, 2, 3]
    )
    evidence = [card["evidence"] for card in payload["cards"]]

    assert evidence[0] == {
        "text": "근거: Weekly 시트 · 매체별 · 검증 표와 값이 같아요 ✓",
        "verification": "match",
    }
    assert evidence[1] == {
        "text": "근거: Weekly 시트 · 매체별 · 검증 표와 값이 달라요. 원본을 확인해 주세요",
        "verification": "mismatch",
    }
    assert evidence[2] == {"text": "근거: 매체 2개 합산", "verification": "none"}


# 최상위 정보(버전·파일·종류·안내·건수·기간·진단 못함 목록)가 맞는지 확인
def test_build_payload_report_fields():
    matched = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC))
    no_match = make_unit("매체A", NO_MATCH_DIRECTIONS, make_rows(NO_MATCH_SPEC), level="media")
    skipped = make_skipped("매체B", "값이 비어 있어요")

    payload = build_payload(
        "a.xlsx",
        make_map("reward"),
        [make_result(matched), make_result(no_match, matched=False)],
        [skipped],
        [5, None],
    )

    assert payload["version"] == 1
    assert payload["fileName"] == "a.xlsx"
    assert payload["reportTitle"] is None
    assert payload["reportType"] == "reward"
    assert payload["notices"] == [REWARD_NOTICE]
    assert payload["counts"] == {"diagnosed": 1, "noMatch": 1, "skipped": 1}
    assert payload["period"] == "4/21~4/27 vs 4/28~5/4"
    assert payload["skipped"] == [
        {"unitName": "매체B", "level": "media", "reason": "값이 비어 있어요"}
    ]


# 단위마다 기간이 다르면 최상위 period가 None인지 확인 (전체는 참고용이라 번호 None)
def test_build_payload_period_none_when_differ():
    first = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC))
    second = make_unit(
        "매체A", MATCH_DIRECTIONS, make_rows(MATCH_SPEC),
        prev="5/5~5/11", curr="5/12~5/18", level="media",
    )

    payload = build_payload(
        "a.xlsx", make_map(), [make_result(first), make_result(second)], [], [None, 2]
    )

    assert payload["period"] is None


# 진단 번호 개수가 결과 개수와 다르면 ValueError인지 확인
def test_build_payload_ids_length_mismatch_raises():
    unit = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC))

    with pytest.raises(ValueError):
        build_payload("a.xlsx", make_map(), [make_result(unit)], [], [])


# 매칭된 결과에 번호가 없거나 패턴 없음 결과에 번호가 있으면 ValueError인지 확인
def test_build_payload_ids_status_mismatch_raises():
    matched = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC))
    no_match = make_unit("전체", NO_MATCH_DIRECTIONS, make_rows(NO_MATCH_SPEC))

    with pytest.raises(ValueError):
        build_payload("a.xlsx", make_map(), [make_result(matched)], [], [None])

    with pytest.raises(ValueError):
        build_payload(
            "a.xlsx", make_map(), [make_result(no_match, matched=False)], [], [3]
        )


# 전체 카드와 매체 단위 하나를 matched로 만드는 테스트 도우미 (참고용 카드 테스트용)
def make_total_and_media_results():
    total = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), level="total")
    media = make_unit("매체A", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), level="media")
    return [make_result(total), make_result(media)]


# 매칭된 매체가 있으면 전체는 참고용이고 패턴 없는 매체는 추가 불가인지 확인
def test_recordable_flags_total_reference_with_media():
    total = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), level="total")
    media_a = make_unit("매체A", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), level="media")
    media_b = make_unit("매체B", NO_MATCH_DIRECTIONS, make_rows(NO_MATCH_SPEC), level="media")

    flags = recordable_flags(
        [make_result(total), make_result(media_a), make_result(media_b, matched=False)]
    )

    assert flags == [False, True, False]


# 매체 없이 전체만 있으면 전체를 추가할 수 있는지 확인
def test_recordable_flags_total_only():
    total = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), level="total")

    assert recordable_flags([make_result(total)]) == [True]


# 매체가 모두 패턴표에 없는 조합이면 전체를 추가할 수 있는지 확인
def test_recordable_flags_total_with_no_match_media():
    total = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC), level="total")
    media = make_unit("매체A", NO_MATCH_DIRECTIONS, make_rows(NO_MATCH_SPEC), level="media")

    flags = recordable_flags([make_result(total), make_result(media, matched=False)])

    assert flags == [True, False]


# 참고용 전체 카드는 번호 없이 원문과 안내 문구를 담는지 확인
def test_build_payload_reference_total_card():
    payload = build_payload(
        "a.xlsx", make_map(), make_total_and_media_results(), [], [None, 5]
    )
    total_card, media_card = payload["cards"]

    assert total_card["unitName"] == "전체"
    assert total_card["diagnosisId"] is None
    assert total_card["recordable"] is False
    assert total_card["kind"] == "diagnosed"
    assert total_card["pattern"] is not None
    assert total_card["notices"][-1] == REFERENCE_NOTICE

    assert media_card["unitName"] == "매체A"
    assert media_card["diagnosisId"] == 5
    assert media_card["recordable"] is True
    assert REFERENCE_NOTICE not in media_card["notices"]


# 참고용 전체 카드에 진단 번호를 주면 ValueError인지 확인
def test_build_payload_reference_total_with_id_raises():
    with pytest.raises(ValueError):
        build_payload(
            "a.xlsx", make_map(), make_total_and_media_results(), [], [4, 5]
        )


# payload가 JSON으로 저장했다 읽어도 똑같은지(튜플 없음) 확인
def test_build_payload_json_roundtrip():
    matched = make_unit("전체", MATCH_DIRECTIONS, make_rows(MATCH_SPEC))
    no_match = make_unit("매체A", NO_MATCH_DIRECTIONS, make_rows(NO_MATCH_SPEC), level="media")
    skipped = make_skipped("매체B", "값이 비어 있어요")

    payload = build_payload(
        "a.xlsx",
        make_map("reward"),
        [make_result(matched), make_result(no_match, matched=False)],
        [skipped],
        [5, None],
    )

    assert json.loads(json.dumps(payload, ensure_ascii=False)) == payload


def make_recorded_payload():
    return {"cards": [{"diagnosisId": 41}, {"diagnosisId": 42}, {"diagnosisId": None}]}


# 진단 id 41, 42, None 카드와 recorded_ids {41}을 넣고, 41 카드만 recorded가 True인지 확인
def test_with_recorded_marks_recorded_cards():
    result = with_recorded(make_recorded_payload(), {41})

    assert [card["recorded"] for card in result["cards"]] == [True, False, False]


# 같은 payload를 넣고, 원본 카드에는 recorded 키가 생기지 않고 반환값이 다른 객체인지 확인
def test_with_recorded_keeps_original_payload():
    payload = make_recorded_payload()

    result = with_recorded(payload, {41})

    assert result is not payload
    assert all("recorded" not in card for card in payload["cards"])
