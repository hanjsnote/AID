from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS

# 추출 결과를 보고 챗봇이 다음에 무엇을 할지 정하는 파일

# 패턴표에 없는 조합일 때의 답변 (대화 기록에서 진단이 끝난 지점을 찾을 때도 씀)
NO_MATCH_MESSAGE = "패턴표에 없는 조합이에요. 관리자에게 문의해 주세요."

def plan_reply(extracted):
    """추출 결과를 보고 챗봇의 다음 행동을 정해 돌려준다"""

    directions = extracted["directions"]
    conflicts = extracted["conflicts"]
    unresolved = extracted["unresolved"]

    # 마지막 말이 지표를 새로 알려 주거나 고친게 아니면 일반 대화로 처리
    if not extracted["is_metric_update"]:
        return {"action": "chat"}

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

def build_message(plan, directions, diagnosis_result=None):
    """행동별 안내 문장을 만들고, 이해한 지표를 뒤에 붙인다"""

    action = plan["action"]

    if action == "ask_conflicts":
        metrics = ", ".join(plan["conflicts"])
        message = f"같은 지표를 서로 다르게 말씀하셨어요: {metrics}. 어느 쪽이 맞는지 알려 주세요."
    elif action == "ask_unresolved":
        expressions = ", ".join(expression.rstrip(".") for expression in plan["unresolved"])
        message = f"이해하지 못한 표현이 있어요: {expressions}. 어떤 지표가 올랐는지 내렸는지 알려 주세요."
    elif action == "ask_missing":
        metrics = ", ".join(plan["missing_metrics"])
        message = f"진단에 필요한 지표가 빠졌어요: {metrics}. 전주 대비 올랐는지 내렸는지 알려 주세요."
    elif action == "hold_unchanged":
        metrics = ", ".join(plan["unchanged_metrics"])
        message = f"변동이 없는 지표가 있어 진단을 보류했어요: {metrics}."
    elif action == "diagnose":
        if diagnosis_result is None:
            raise ValueError("진단 행동에는 진단 결과가 필요합니다")
        message = format_diagnosis(diagnosis_result)
    else:
        raise ValueError(f"안내 문장이 없는 행동입니다: {action}")

    if directions:
        message += "\n\n이해한 지표:\n" + format_directions(directions)

    return message

def format_diagnosis(diagnosis_result):
    """패턴 조회 결과를 사용자에게 보여 줄 문장으로 만든다"""

    status = diagnosis_result["status"]

    if status == "matched":
        pattern = diagnosis_result["pattern"]
        return (
            f"패턴 {pattern['pattern_id']}\n"
            f"- 진단: {pattern['diagnosis']}\n"
            f"- 인사이트(가설): {pattern['insight']}\n"
            f"- 추천 실행: {pattern['recommended_action']}\n"
            f"- 검증 지표: {pattern['validation_metric']}"
        )

    if status == "no_match":
        return NO_MATCH_MESSAGE

    raise ValueError(f"문장을 만들 수 없는 진단 상태입니다: {status}")
