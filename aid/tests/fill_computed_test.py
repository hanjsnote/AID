import pytest
from aid.engine.direction import UP, DOWN
from aid.engine.fill_computed import infer_missing, fill_computed_metrics

RELATION = ("매체비", "CPM", "노출수")

# result(매체비↓)와 right(노출수↑) 값이 다르면 left(CPM↓) 값을 추론하는 테스트
def test_infers_left_when_result_and_right_are_opposite():
    directions = {"매체비": DOWN, "노출수": UP}

    result = infer_missing(RELATION, directions)

    assert result == ("CPM", DOWN)

# result(매체비↓)와 right(노출수↓) 같은 방향일 때 None을 반환하는지 테스트
def test_returns_none_when_result_and_right_are_same_direction():
    directions = {"매체비": DOWN, "노출수": DOWN}

    result = infer_missing(RELATION, directions)

    assert result is None

# left(CPM↓)와 right(노출수↓)가 같은 방향이면 result(매체비↓)값을 추론하는 테스트
def test_infers_result_when_factors_are_same_direction():
    directions = {"CPM": DOWN, "노출수": DOWN}

    result = infer_missing(RELATION, directions)

    assert result == ("매체비", DOWN)

#  result(매체비↓)만 있을 경우 None을 반환하는지 테스트
def test_returns_none_when_two_metrics_are_missing():
    directions = {"매체비": DOWN}

    result = infer_missing(RELATION, directions)

    assert result is None

# result, left, right가 전부 있을경우 None을 반환하는지 테스트
def test_returns_none_when_nothing_is_missing():
    directions = {"매체비": DOWN, "노출수": DOWN, "CPM":DOWN}

    result = infer_missing(RELATION, directions)

    assert result is None

# 곱셈 관계로 확정할 수 없는 입력은 채우지 않고, 채운 목록도 비어 있는지 확인한다.
def dest_does_not_fill_when_undetermined():
    directions = {"노출수": UP, "클릭수": UP, "매체비": UP}

    filled, added = fill_computed_metrics(directions)

    assert filled == directions
    assert added == []

# CPC↓, CTR↓, 노출수↓만 있을 때 클릭수↓, 매체비↓, CPM↓가 채워지는지 테스트
def test_fills_chain():
    directions = {"CPC": DOWN, "CTR": DOWN, "노출수": DOWN}

    filled, added = fill_computed_metrics(directions)

    assert set(added) == {"클릭수", "매체비", "CPM"}

    assert filled["클릭수"] == DOWN
    assert filled["매체비"] == DOWN
    assert filled["CPM"] == DOWN

# 호출 후에도 입력 딕셔너리가 그대로인지 확인한다.
def test_does_not_modify_input():
    directions = {"CPC": DOWN, "CTR": DOWN, "노출수": DOWN}
    original = dict(directions)

    fill_computed_metrics(directions)

    assert directions == original 


# 추론이 가능해도 선택 지표(CPA)는 채우지 않는지 확인
def test_does_not_fill_optional_metric():
    directions = {"CPC": DOWN, "CTR": DOWN, "노출수": DOWN, "매체비": DOWN, "전환수": UP}

    filled, added = fill_computed_metrics(directions)

    assert "CPA" not in filled
    assert "CPA" not in added

# 필수 지표 6개가 전부 입력하면 [] 반환하는지 테스트
def test_returns_empty_added_when_complete():
    directions = {"CPC": DOWN, "CTR": DOWN, "노출수": DOWN, "클릭수": DOWN, "매체비": DOWN, "CPM": DOWN}
    
    filled, added = fill_computed_metrics(directions)

    assert filled == directions
    assert added == []
