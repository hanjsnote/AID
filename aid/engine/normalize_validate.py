from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS
from aid.engine.direction import UP, DOWN


def validate_normalized(result):
    """LLM이 돌려준 정규화 결과의 모양을 검사한다. 이상하면 ValueError."""

    if not isinstance(result, dict):
        raise ValueError("결과는 딕셔너리여야 합니다")

    for key in ("directions", "unresolved"):
        if key not in result:
            raise ValueError(f"결과에 '{key}' 키가 없습니다")

    if not isinstance(result["directions"], dict):
        raise ValueError("directions는 딕셔너리여야 합니다")
    if not isinstance(result["unresolved"], list):
        raise ValueError("unresolved는 리스트여야 합니다")

    allowed = set(REQUIRED_METRICS + OPTIONAL_METRICS)

    for metric in result["directions"]:
        if metric not in allowed:
            raise ValueError(f"알 수 없는 지표 이름입니다: {metric}")

    for metric, direction in result["directions"].items():
        if direction not in (UP, DOWN, None):
            raise ValueError(f"허용되지 않는 방향 값입니다: {metric}={direction}")

    for term in result["unresolved"]:
        if not isinstance(term, str):
            raise ValueError(f"unresolved에는 문자열만 들어갈 수 있습니다: {term!r}")

    if not isinstance(result["is_metric_update"], bool):
        raise ValueError("is_metric_update는 True 또는 False여야 합니다")