import pytest
from aid.engine.direction import UP, DOWN
from aid.engine.relations import find_contradictions

# 노출수↓, 클릭수↑, CTR(클릭률)↓는 모순이라 문제가 1개 나오는지 테스트
def test_returns_one_problem_for_contradiction():
    directions = {"노출수": DOWN, "클릭수": UP, "CTR": DOWN}

    problems = find_contradictions(directions)

    assert len(problems) == 1

# 노출수↓, 클릭수↓, CTR(클릭률)↓ 정상 입력일 때 [] 반환되는지 테스트
def test_returns_no_problem_for_conditions():
    directions = {"노출수": DOWN, "클릭수": DOWN, "CTR": DOWN}

    problems = find_contradictions(directions)

    assert problems == []

# 노출수↓, CTR(클릭률)↑이면 클릭수가 ↑여도 ↓여도 모순이 아닌지 테스트
@pytest.mark.parametrize("click_direction", [UP, DOWN])
def test_return_no_problem_for_double_conditions(click_direction):
    directions = {"노출수": DOWN, "CTR": UP, "클릭수": click_direction}

    problems = find_contradictions(directions)

    assert problems == []

# 지표 부족시 검사를 건너뛰는지 테스트
def test_return_skipped_for_insufficient_conditions():
    directions = {"클릭수": UP, "CTR": DOWN}

    problems = find_contradictions(directions)

    assert problems == []

# 모순 2개 동시일때 정확히 문제가 2개 나오는지 테스트
def test_returns_double_problem_for_double_contradiction():
    directions = {"노출수": DOWN, "클릭수": UP, "CTR": DOWN, "CPC": DOWN, "CPM": UP, "매체비": DOWN}

    problems = find_contradictions(directions)

    assert len(problems) == 2

# 클릭수만 있고 곱하는 지표가 없어도 검사를 건너뛰는지 테스트
def test_returns_skipped_when_result_exists():
    directions = {"클릭수": UP}

    problems = find_contradictions(directions)

    assert problems == []