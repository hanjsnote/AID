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

def build_message(plan, directions):
    """행동별 안내 문장을 만들고, 이해한 지표를 뒤에 붙인다"""

    action = plan["action"]

    if action == "ask_conflicts":
        metrics = ", ".join(plan["conflicts"])
        message = f"같은 지표를 서로 다르게 말씀하셨어요: {metrics}. 어느 쪽이 맞는지 알려 주세요."
    elif action == "ask_unresolved":
        expressions = ", ".join(plan["unresolved"])
        message = f"이해하지 못한 표현이 있어요: {expressions}. 어떤 지표가 올랐는지 내렸는지 알려 주세요."
    elif action == "ask_missing":
        metrics = ", ".join(plan["missing_metrics"])
        message = f"진단에 필요한 지표가 빠졌어요: {metrics}. 전주 대비 올랐는지 내렸는지 알려 주세요."
    elif action == "hold_unchanged":
        metrics = ", ".join(plan["unchanged_metrics"])
        message = f"변동이 없는 지표가 있어 진단을 보류했어요: {metrics}."
    else:
        raise ValueError(f"안내 문장이 없는 행동입니다: {action}")

    if directions:
        message += "\n\n이해한 지표:\n" + format_directions(directions)

    return message

