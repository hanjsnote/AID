import pytest
from aid.engine.direction import UP, DOWN, compute_direction

# 이번주가 더 클때 반환값 UP 테스트
def test_returns_up_when_this_week_is_larger():
    assert compute_direction(120, 100) == UP
    
# 이번주가 더 작을때 반환값 DOWN 테스트
def test_returns_down_when_this_week_is_small():
    assert compute_direction(80, 100) == DOWN

# 이번주가 같을때 None을 반환하는지 테스트
def test_returns_none_when_this_week_is_same():
    assert compute_direction(100, 100) == None

# 전주가 0일때 → 숫자로 보고 반환값 UP 테스트
def test_returns_up_when_this_lastweek_is_zero():
    assert compute_direction(50, 0) == UP

# 숫자가 아닐시 ValueError 반환하는지 테스트
def test_raises_value_error_when_not_a_number():
    with pytest.raises(ValueError):
        compute_direction("abc", 100)

# 둘 다 0일 때 None을 반환하는지 테스트
def test_returns_none_when_both_are_zero():
    assert compute_direction(0, 0) is None

# bool에 대해 ValueError를 발생시키는지 테스트
def test_raises_value_error_for_bool():
    with pytest.raises(ValueError):
        compute_direction(True, 100)

# None이거나 문자열이면 ValueError를 발생하는지 테스트
def test_raises_value_error_for_none_and_comma_string():
    with pytest.raises(ValueError):
        compute_direction(None, 100)
    with pytest.raises(ValueError):
        compute_direction("1200", 100)