import pytest

from aid.engine.chat_flow import plan_reply, format_directions, build_message, format_diagnosis
from aid.engine.direction import UP, DOWN
from aid.engine.metrics import REQUIRED_METRICS


# 추출 결과를 보고 챗봇이 다음에 무엇을 할지 정하는 규칙을 확인하는 파일

# ask_conflicts: 어느 지표가 상충되는지 알려 주고 어느 쪽이 맞는지 묻기
# ask_unresolved: 이해 못 한 표현을 보여 주고 방향을 묻기
# ask_missing: 빠진 필수 지표를 알려 주고 변동을 묻기
# hold_unchanged: 변동 없는 지표 때문에 진단을 보류한다고 알려 주기


def make_extracted(directions=None, unresolved=None, conflicts=None, is_metric_update=True):
    """테스트용 추출 결과를 만든다"""
    return {
        "directions": directions or {},
        "unresolved": unresolved or [],
        "conflicts": conflicts or [],
        "is_metric_update": is_metric_update,
    }


def all_required(direction=UP):
    """필수 지표 6개를 모두 같은 방향으로 채운 딕셔너리를 만든다"""
    return {metric: direction for metric in REQUIRED_METRICS}

def make_pattern():
    """테스트용 가짜 패턴을 만든다 (실제 패턴표 내용은 쓰지 않는다)"""
    return {
        "pattern_id": "T-0001",
        "diagnosis": "테스트 진단",
        "insight": "테스트 인사이트",
        "recommended_action": "테스트 실행",
        "validation_metric": "테스트 검증",
    }


# 지표를 하나도 말하지 않았으면 일반 대화로 넘기는지 확인
def test_plan_reply_chat_when_no_metrics():
    
    result = plan_reply(make_extracted())

    assert result == {"action": "chat"}

# 같은 지표가 상충되게 언급되면 어느쪽 되묻는지 확인
def test_plan_reply_asks_conflicts():

    directions = all_required()
    conflicts = ["클릭수"]

    result = plan_reply(make_extracted(directions=directions, conflicts=conflicts))

    assert result == {"action": "ask_conflicts", "conflicts": ["클릭수"]}

# 해석 못 한 표현만 있어도 일반 대화로 빠지지 않고 되묻는지 확인
def test_plan_reply_asks_unresolved():

    unresolved = ["노출이 좀 그렇다"]

    result = plan_reply(make_extracted(unresolved=unresolved))

    assert result == {"action": "ask_unresolved", "unresolved": ["노출이 좀 그렇다"]}

# 필수 지표가 빠지면 빠진 지표를 되묻는지 확인
def test_plan_reply_asks_missing():

    directions = all_required()
    del directions["CPM"]

    result = plan_reply(make_extracted(directions=directions))

    assert result == {"action": "ask_missing", "missing_metrics": ["CPM"]}

# 필수 지표가 변동없음이면 진단을 보류하는지 확인
def test_plan_reply_holds_when_required_unchanged():

    directions = all_required()
    directions["CPC"] = None

    result = plan_reply(make_extracted(directions=directions))

    assert result == {"action": "hold_unchanged", "unchanged_metrics":["CPC"]}

# 필수 6개가 모두 있으면 패턴 조회로 가는지 확인
def test_plan_reply_diagnose_when_required_complete():

    directions = all_required(DOWN)

    result = plan_reply(make_extracted(directions=directions))

    assert result == {"action": "diagnose"}

# 선택 지표가 같이 있어도 패턴 조회로 가는지 확인
def test_plan_reply_diagnose_with_optional():

    directions = all_required()
    directions["전환수"] = DOWN

    result = plan_reply(make_extracted(directions=directions))

    assert result == {"action": "diagnose"}

# 선택 지표가 변동 없음이어도 진단을 보류하는지 확인
def test_plan_reply_holds_when_optional_unchanged():
    directions = all_required()
    directions["전환수"] = None

    result = plan_reply(make_extracted(directions=directions))

    assert result == {"action": "hold_unchanged", "unchanged_metrics": ["전환수"]}

# 지표가 모두 있어도 마지막 말이 지표를 알려 준게 아니면 일반 대화로 넘기는지 확인
def test_plan_reply_chat_when_not_metric_update():
    extracted = make_extracted(directions=all_required())
    extracted["is_metric_update"] = False

    result = plan_reply(extracted)

    assert result == {"action": "chat"}


# 이해한 지표 방향이 한 줄씩 문장으로 만들어지는지 확인
def test_format_directions_lists_each_metric():
    result = format_directions({"노출수": UP, "클릭수": DOWN})

    assert result == "- 노출수: ↑ 상승\n- 클릭수: ↓ 하락"

# 변동 없음(None)이 "변동 없음" 글자로 나오는지 확인
def test_format_directions_shows_unchanged():
    result = format_directions({"CPC": None})

    assert result == "- CPC: 변동 없음"

# 입력 순서가 달라도 필수 지표 순서로 나오는지 확인
def test_format_directions_keeps_metric_order():
    result = format_directions({"CTR": UP, "노출수": DOWN})

    assert result == "- 노출수: ↓ 하락\n- CTR: ↑ 상승"

# 선택 지표가 필수 지표 뒤에 나오는지 확인
def test_format_directions_puts_optional_last():
    result = format_directions({"전환수": DOWN, "노출수": UP})

    assert result == "- 노출수: ↑ 상승\n- 전환수: ↓ 하락"

# 지표가 없으면 빈 문장이 나오는지 확인
def test_format_directions_empty():
    result = format_directions({})

    assert result == ""

# 상충된 지표를 되묻는 문장에 해당 지표 이름이 들어 있는지 확인
def test_build_message_ask_conflicts_mentions_metric():
    plan = {"action": "ask_conflicts", "conflicts": ["클릭수"]}

    result = build_message(plan, {})

    assert "클릭수" in result

# 해석 못 한 표현이 되묻는 문장에 그대로 들어 있는지 확인
def test_build_message_ask_unresolved_mentions_expression():
    plan = {"action": "ask_unresolved", "unresolved": ["노출이 좀 그렇다"]}

    result = build_message(plan, {})

    assert "노출이 좀 그렇다" in result

# 빠진 필수 지표가 모두 문장에 들어 있는지 확인
def test_build_message_ask_missing_mentions_all_missing():
    plan = {"action": "ask_missing", "missing_metrics": ["CPM", "CTR"]}

    result = build_message(plan, {})

    assert "CPM" in result
    assert "CTR" in result

# 변동 없는 지표 이름이 보류 안내에 들어 있는지 확인
def test_build_message_hold_unchanged_mentions_metric():
    plan = {"action": "hold_unchanged", "unchanged_metrics": ["CPC"]}

    result = build_message(plan, {})

    assert "CPC" in result

# 이해한 지표 방향이 문장 끝에 붙는지 확인
def test_build_message_shows_understood_directions():
    plan = {"action": "ask_missing", "missing_metrics": ["CPM"]}

    result = build_message(plan, {"노출수": UP})

    assert "이해한 지표" in result
    assert "- 노출수: ↑ 상승" in result

# 이해한 지표가 없으면 그 부분을 붙이지 않는지 확인
def test_build_message_hides_understood_when_empty():
    plan = {"action": "ask_unresolved", "unresolved": ["애매함"]}

    result = build_message(plan, {})

    assert "이해한 지표" not in result


# 패턴이 매칭되면 패턴ID, 진단, 인사잍트, 추천 실행, 검증 지표가 모두 문장에 들어 있는지 확인
def test_format_diagnosis_matched_shows_all_fields():
    diagnosis_result = {"status": "matched", "pattern": make_pattern()}

    result = format_diagnosis(diagnosis_result)

    assert "T-0001" in result
    assert "테스트 진단" in result
    assert "테스트 인사이트" in result
    assert "테스트 실행" in result
    assert "테스트 검증" in result

# 패턴표에 없는 조합이면 관리자 문의 안내가 나오는지 확인
def test_format_diagnosis_no_match_asks_admin():
    diagnosis_result = {"status": "no_match", "input": {}}

    result = format_diagnosis(diagnosis_result)

    assert "관리자" in result

# 지표가 부족한 상태는 문장을 만들지 않고 에러를 내는지 확인
def test_format_diagnosis_rejects_insufficient():
    diagnosis_result = {"status": "insufficient", "missing_metrics": ["CPM"]}

    with pytest.raises(ValueError): 
        format_diagnosis(diagnosis_result)

# 진단 행동이면 진단 결과 문장과 이해한 지표가 같이 나오는지 확인
def test_build_message_diagnose_includes_result():
    plan = {"action": "diagnose"}
    directions = {"노출수": UP}
    diagnosis_result = {"status": "matched", "pattern": make_pattern()}

    result = build_message(plan, directions, diagnosis_result)

    assert "테스트 진단" in result
    assert "이해한 지표" in result

# 진단 행동인데 진단 결과를 안 주면 에러를 내는지 확인
def test_build_message_diagnose_requires_result():
    plan = {"action": "diagnose"}

    with pytest.raises(ValueError):
        build_message(plan, {})

# 마침표로 끝나는 이해 못 한 표현을 넣었을 때 문장에 마침표가 겹치지 않는지 확인
def test_build_message_unresolved_no_double_period():
    plan = {"action": "ask_unresolved", "unresolved": ["불분명합니다."]}

    result = build_message(plan, {})

    assert "불분명합니다" in result
    assert ".." not in result
