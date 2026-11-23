import pytest
from aid.engine.direction import UP, DOWN
from aid.engine.fill_computed import infer_missing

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
