from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS

# 추출 결과를 보고 챗봇이 다음에 무엇을 할지 정하는 파일

def plan_reply(extracted):
    """추출 결과를 보고 챗봇의 다음 행동을 정해 돌려준다"""

    directions = extracted["directions"]
    conflicts = extracted["conflicts"]
    unresolved = extracted["unresolved"]

    if conflicts:
        return {"action": "ask_conflicts", "conflicts": conflicts}

    if unresolved:
        return {"action": "ask_unresolved", "unresolved": unresolved}

    # 지표가 없으면 일반 대화로 처리
    if not directions:
        return {"action": "chat"}

    missing_metric = [
        metric for metric in REQUIRED_METRICS
        if metric not in directions
    ]

    if missing_metric:
        return {"action": "ask_missing", "missing_metrics": missing_metric}

    unchanged_metrics = [
        metric for metric, direction in directions.items() 
        if direction is None
    ]

    if unchanged_metrics:
        return {"action": "hold_unchanged", "unchanged_metrics": unchanged_metrics}

    return {"action": "diagnose"}


def format_directions(directions):
    """이해한 지표 방향을 한 줄씩 보여 주는 문장을 만든다"""

    lines = []

    for metric in [*REQUIRED_METRICS, *OPTIONAL_METRICS]:
        if metric not in directions:
            continue

        direction = directions[metric]
        text = "변동 없음" if direction is None else direction
        lines.append(f"- {metric}: {text}")

    return "\n".join(lines)