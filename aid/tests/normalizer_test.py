import pytest

from aid.engine.direction import UP, DOWN
from aid.llm.normalizer import to_direction

# "up" 코드값이 상승 상수로 바뀌는지 확인
def test_converts_up():
    assert to_direction("up") == UP

# 하락 코드값 변환
def test_converts_down():
    assert to_direction("down") == DOWN

# 변동 없음은 None
def test_converts_unchanged():
    assert to_direction("unchanged") is None

# 모르는 코드값 거부
def test_rejects_unknown_code():
    with pytest.raises(ValueError, match="허용되지 않는 방향 코드"):
        to_direction("increase")

# 코드값 자체가 없으면 거부
def test_rejects_none():
    with pytest.raises(ValueError, match="허용되지 않는 방향 코드"):
        to_direction(None)