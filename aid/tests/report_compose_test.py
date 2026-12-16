import pytest

from aid.engine.metrics import OPTIONAL_METRICS, REQUIRED_METRICS
from aid.report.compose import _STYLES, format_row_values

# format_row_values가 지표별 표시 방식과 자릿수 늘리기를 맞게 하는지 확인하는 테스트 파일.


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
