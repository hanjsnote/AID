from aid.engine.direction import UP, DOWN

def to_direction(code):
    """LLM이 돌려준 방향 코드값을 엔진의 방향 값으로 바꾼다."""

    if code == "up":
        return UP

    if code == "down":
        return DOWN

    if code == "unchanged":
        return None
    
    raise ValueError(f"허용되지 않는 방향 코드입니다: {code!r}")