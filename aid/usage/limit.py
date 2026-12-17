import math
import threading
import time

# 사용자별 1시간 사용 점수(한도 100점)를 메모리에 세고, 넘으면 막는 파일

LIMIT_POINTS = 100
WINDOW_SECONDS = 3600
CHAT_POINTS = 5
REPORT_POINTS = 10
CARD_POINTS = 5
LIMIT_MESSAGE = "1시간 사용 한도를 다 썼어요. {minutes}분 뒤에 다시 시도해 주세요."

usage_records: dict[int, list[tuple[float, int]]] = {}
usage_lock = threading.Lock()


class UsageLimitError(Exception):
    """한도를 넘었을 때 던지는 에러 (기다려야 하는 분을 minutes에 담음)"""

    def __init__(self, minutes: int):
        self.minutes = minutes
        super().__init__(LIMIT_MESSAGE.format(minutes=minutes))


def now() -> float:
    """현재 시각(초). 테스트에서 이 함수를 바꿔 시간을 흉내 냄"""
    return time.monotonic()


def wait_minutes(records: list[tuple[float, int]], points: int, current: float) -> int:
    """오래된 기록이 차례로 빠져 points를 쓸 수 있게 될 때까지의 분 (올림, 최소 1)"""
    used = sum(spent for _, spent in records)
    wait_seconds = 0.0
    for recorded_at, spent in records:
        if used + points <= LIMIT_POINTS:
            break
        used -= spent
        wait_seconds = recorded_at + WINDOW_SECONDS - current
    return max(1, math.ceil(wait_seconds / 60))


def spend(user_id: int, points: int) -> None:
    """점수를 씀. 한도를 넘으면 기록하지 않고 UsageLimitError를 던짐 (한도보다 큰 점수는 ValueError)"""
    if points > LIMIT_POINTS:
        raise ValueError("한도보다 큰 점수는 쓸 수 없어요")

    with usage_lock:
        current = now()
        records = [
            (recorded_at, spent)
            for recorded_at, spent in usage_records.get(user_id, [])
            if current - recorded_at < WINDOW_SECONDS
        ]
        used = sum(spent for _, spent in records)

        if used + points > LIMIT_POINTS:
            usage_records[user_id] = records
            raise UsageLimitError(wait_minutes(records, points, current))

        records.append((current, points))
        usage_records[user_id] = records


def used_points(user_id: int) -> int:
    """최근 1시간에 쓴 점수 합계를 돌려줌 (확인용, 기록은 바꾸지 않음)"""
    with usage_lock:
        current = now()
        return sum(
            spent
            for recorded_at, spent in usage_records.get(user_id, [])
            if current - recorded_at < WINDOW_SECONDS
        )


def reset_usage() -> None:
    """모든 사용 기록을 지움 (테스트용)"""
    with usage_lock:
        usage_records.clear()
