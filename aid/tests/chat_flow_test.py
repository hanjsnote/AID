from aid.engine.chat_flow import plan_reply, format_directions
from aid.engine.direction import UP, DOWN
from aid.engine.metrics import REQUIRED_METRICS


# 추출 결과를 보고 챗봇이 다음에 무엇을 할지 정하는 규칙을 확인하는 파일


def make_extracted(directions=None, unresolved=None, conflicts=None):
    """테스트용 추출 결과를 만든다"""
    return {
        "directions": directions or {},
        "unresolved": unresolved or [],
        "conflicts": conflicts or [],
    }


def all_required(direction=UP):
    """필수 지표 6개를 모두 같은 방향으로 채운 딕셔너리를 만든다"""
    return {metric: direction for metric in REQUIRED_METRICS}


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