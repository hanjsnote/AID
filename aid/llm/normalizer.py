from aid.engine.direction import UP, DOWN
from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS

# LLM 응답 틀
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "directions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "metric": {
                        "type": "string",
                        "enum": list(REQUIRED_METRICS + OPTIONAL_METRICS),
                    },
                    "direction": {
                        "type": "string",
                        "enum": ["up", "down", "unchanged"],
                    },
                },
                "required": ["metric", "direction"],
                "additionalProperties": False,
            },
        },
        "unresolved": {
            "type": "array",
            "items": {"type": "string"},
        },
        "is_metric_update": {
            "type": "boolean",
        },
    },
    "required": ["directions", "unresolved", "is_metric_update"],
    "additionalProperties": False,
}


def to_direction(code):
    """LLM이 돌려준 방향 코드값을 엔진의 방향 값으로 바꾼다."""

    if code == "up":
        return UP

    if code == "down":
        return DOWN

    if code == "unchanged":
        return None
    
    raise ValueError(f"허용되지 않는 방향 코드입니다: {code!r}")

def merge_directions(items):
    """LLM이 보낸 지표 목록을 방향 딕셔너리와 충돌 목록으로 바꾼다."""

    directions = {}
    conflicts = []

    for item in items:
        metric = item["metric"]
        direction = to_direction(item["direction"])

        if metric in conflicts:
            continue

        if metric in directions and directions[metric] != direction:
            del directions[metric]
            conflicts.append(metric)
            continue
        
        directions[metric] = direction

    return directions, conflicts