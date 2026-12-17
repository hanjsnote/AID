import pytest

from aid.usage.limit import (
    LIMIT_MESSAGE,
    LIMIT_POINTS,
    WINDOW_SECONDS,
    UsageLimitError,
    reset_usage,
    spend,
)

# 사용자별 1시간 사용 한도(aid/usage/limit.py)를 확인하는 테스트.
# 시각은 limit.now를 가짜로 바꿔 흉내 내고, 테스트 앞뒤로 기록을 비운다.


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """기록을 비우고, 테스트가 직접 움직일 수 있는 가짜 시계를 돌려줌 (clock[0]이 현재 시각)"""
    reset_usage()
    now = [1000.0]
    monkeypatch.setattr("aid.usage.limit.now", lambda: now[0])
    yield now
    reset_usage()


# 5점씩 20번(=100점)은 모두 통과하는지 확인
def test_spend_allows_up_to_limit():
    for _ in range(20):
        spend(1, 5)


# 100점을 다 쓴 뒤 5점을 더 쓰면 UsageLimitError인지 확인
def test_spend_rejects_over_limit():
    for _ in range(20):
        spend(1, 5)

    with pytest.raises(UsageLimitError):
        spend(1, 5)


# 95점 사용 후 10점이 거절돼도 기록되지 않아, 이어서 5점은 통과하는지 확인
def test_spend_rejected_not_recorded():
    spend(1, 95)

    with pytest.raises(UsageLimitError):
        spend(1, 10)

    spend(1, 5)


# 100점을 쓰고 3600초가 지나면 기록이 빠져 5점이 통과하는지 확인
def test_spend_window_expires(clock):
    spend(1, 100)
    clock[0] += WINDOW_SECONDS

    spend(1, 5)


# t0에 50, 30분 뒤 50을 쓰고 40분 시점에 10점을 쓰려 하면 첫 기록이 빠질 때까지 20분인지 확인
def test_wait_minutes_until_enough_expires(clock):
    spend(1, 50)
    clock[0] += 30 * 60
    spend(1, 50)
    clock[0] += 10 * 60

    with pytest.raises(UsageLimitError) as error:
        spend(1, 10)

    assert error.value.minutes == 20
    assert str(error.value) == LIMIT_MESSAGE.format(minutes=20)


# 남은 시간이 30초면 분 단위로 올려 1분이 되는지 확인
def test_wait_minutes_rounds_up(clock):
    spend(1, 100)
    clock[0] += WINDOW_SECONDS - 30

    with pytest.raises(UsageLimitError) as error:
        spend(1, 5)

    assert error.value.minutes == 1


# 사용자 A가 100점을 써도 사용자 B는 5점이 통과하는지 확인
def test_spend_separate_per_user():
    spend(1, 100)

    spend(2, 5)


# 한도보다 큰 105점은 ValueError인지 확인
def test_spend_over_limit_points_raises():
    with pytest.raises(ValueError):
        spend(1, LIMIT_POINTS + 5)


# 100점을 쓰고 reset_usage()를 부르면 5점이 통과하는지 확인
def test_reset_usage():
    spend(1, 100)
    reset_usage()

    spend(1, 5)
