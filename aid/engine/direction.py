UP = "↑ 상승"
DOWN = "↓ 하락"
NOT_INCLUDED = "미포함"

def compute_direction(this_week, last_week):
    """이번 주와 전주 값을 비교해 방향을 반환한다. 같으면 None."""

    for value in (this_week, last_week):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"숫자가 아닌 값입니다: {value!r}")

    if this_week > last_week:
        return UP
    if this_week < last_week:
        return DOWN
    return None