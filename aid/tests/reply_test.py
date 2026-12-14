import pytest

from aid.engine.direction import UP, NOT_INCLUDED
from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS
from aid.reply import make_reply

# 대화 기록을 받아 답변 글을 만드는 make_reply를 확인하는 테스트

HISTORY = [{"role": "user", "content": "안녕"}]


# 모든 테스트에서 지표 추출을 가짜로 바꿔 실제 호출을 막음 (기본은 지표 없음)
@pytest.fixture(autouse=True)
def fake_extractor(monkeypatch):
    monkeypatch.setattr("aid.reply.OpenAI", lambda: None)
    monkeypatch.setattr(
        "aid.reply.extract_directions",
        lambda client, messages: {
            "directions": {},
            "unresolved": [],
            "conflicts": [],
            "is_metric_update": False
        },
    )


# 대화 3개를 넣었을 때 OpenAI에 그대로 넘어가고 답이 오는지 확인
def test_make_reply_passes_messages(monkeypatch):
    received = []

    def fake_generate_reply(messages):
        received.extend(messages)
        return "가짜 답변"

    monkeypatch.setattr("aid.reply.generate_reply", fake_generate_reply)

    history = [
        {"role": "user", "content": "내 이름은 JS야"},
        {"role": "assistant", "content": "반가워요"},
        {"role": "user", "content": "내 이름이 뭐야?"},
    ]
    reply = make_reply(history, history).text

    assert reply == "가짜 답변"
    assert received == history


# 지표를 일부만 말하면 GPT 대화 대신 빠진 지표를 되묻는지 확인
def test_make_reply_asks_missing_metrics(monkeypatch):
    def fake_extract_directions(client, messages):
        return {"directions": {"클릭수": "↑ 상승"}, "unresolved": [], "conflicts": [], "is_metric_update": True}

    monkeypatch.setattr("aid.reply.OpenAI", lambda: None)
    monkeypatch.setattr("aid.reply.extract_directions", fake_extract_directions)

    reply = make_reply(HISTORY, HISTORY).text

    assert "빠졌어요" in reply
    assert "노출수" in reply


# 필수 6개를 모두 말하면 패턴을 찾아 진단 결과를 답하는지 확인
def test_make_reply_returns_diagnosis(monkeypatch):
    directions = {metric: UP for metric in REQUIRED_METRICS}
    pattern = {
        "pattern_id": "T-0001",
        "required_directions": directions,
        "optional_directions": {metric: NOT_INCLUDED for metric in OPTIONAL_METRICS},
        "diagnosis": "테스트 진단",
        "insight": "테스트 인사이트",
        "recommended_action": "테스트 실행",
        "validation_metric": "테스트 검증",
    }

    monkeypatch.setattr(
        "aid.reply.extract_directions",
        lambda client, messages: {"directions": directions, "unresolved": [], "conflicts": [], "is_metric_update": True},
    )
    monkeypatch.setattr("aid.reply.get_patterns", lambda: [pattern])

    reply = make_reply(HISTORY, HISTORY).text

    assert "T-0001" in reply
    assert "테스트 진단" in reply


# 필수 6개가 모두 뽑혀도 마지막 말이 지표를 알려 준 게 아니면 진단 대신 GPT가 답하는지 확인
def test_make_reply_follow_up_skips_diagnosis(monkeypatch):
    directions = {metric: UP for metric in REQUIRED_METRICS}

    monkeypatch.setattr(
        "aid.reply.extract_directions",
        lambda client, messages: {"directions": directions, "unresolved": [], "conflicts": [], "is_metric_update": False},
    )
    monkeypatch.setattr("aid.reply.generate_reply", lambda messages: "가짜 답변")

    reply = make_reply(HISTORY, HISTORY).text

    assert reply == "가짜 답변"


def use_all_required_metrics(monkeypatch, diagnose_result):
    """필수 6개를 모두 뽑은 것처럼 꾸미고, diagnose가 정해 준 결과를 돌려주게 바꿈. 넘겨받은 방향 목록을 돌려줌"""
    directions = {metric: UP for metric in REQUIRED_METRICS}
    received = []

    def fake_diagnose(input_directions, patterns):
        received.append(dict(input_directions))
        return diagnose_result

    monkeypatch.setattr(
        "aid.reply.extract_directions",
        lambda client, messages: {"directions": directions, "unresolved": [], "conflicts": [], "is_metric_update": True},
    )
    monkeypatch.setattr("aid.reply.get_patterns", lambda: [])
    monkeypatch.setattr("aid.reply.diagnose", fake_diagnose)
    return received


# 패턴을 찾은 가짜 진단을 넣었을 때 pattern_id와 diagnose에 넘긴 방향이 결과에 담기는지 확인
def test_make_reply_returns_diagnosis_when_matched(monkeypatch):
    pattern = {
        "pattern_id": "T-0001",
        "diagnosis": "테스트 진단",
        "insight": "테스트 인사이트",
        "recommended_action": "테스트 실행",
        "validation_metric": "테스트 검증",
    }
    received = use_all_required_metrics(monkeypatch, {"status": "matched", "pattern": pattern})

    result = make_reply(HISTORY, HISTORY)

    assert result.diagnosis.pattern_id == "T-0001"
    assert result.diagnosis.directions == received[0]
    assert isinstance(result.text, str)


# 필수 지표가 빠진 추출 결과를 넣었을 때 되묻기만 하고 진단은 하지 않는지 확인
def test_make_reply_returns_no_diagnosis_when_asking(monkeypatch):
    diagnose_calls = []

    monkeypatch.setattr(
        "aid.reply.extract_directions",
        lambda client, messages: {"directions": {"클릭수": UP}, "unresolved": [], "conflicts": [], "is_metric_update": True},
    )
    monkeypatch.setattr("aid.reply.diagnose", lambda *args: diagnose_calls.append(args))

    result = make_reply(HISTORY, HISTORY)

    assert "빠졌어요" in result.text
    assert result.diagnosis is None
    assert diagnose_calls == []


# 표에 없는 조합(no_match)이면 diagnosis가 None인지 확인
def test_make_reply_returns_no_diagnosis_when_no_match(monkeypatch):
    use_all_required_metrics(monkeypatch, {"status": "no_match", "input": {}})

    result = make_reply(HISTORY, HISTORY)

    assert result.diagnosis is None


# 일반 대화를 넣었을 때 diagnosis가 None인지 확인
def test_make_reply_returns_no_diagnosis_for_chat(monkeypatch):
    monkeypatch.setattr("aid.reply.plan_reply", lambda extracted: {"action": "chat"})
    monkeypatch.setattr("aid.reply.generate_reply", lambda messages: "가짜 답변")

    result = make_reply(HISTORY, HISTORY)

    assert result.diagnosis is None


# 추출용 기록과 대화용 기록을 다르게 넣었을 때 추출과 일반 대화에 각각 맞는 기록이 넘어가는지 확인
def test_make_reply_uses_extraction_history(monkeypatch):
    received = {}

    def fake_extract_directions(client, messages):
        received["extract"] = messages
        return {"directions": {}, "unresolved": [], "conflicts": [], "is_metric_update": False}

    def fake_generate_reply(messages):
        received["chat"] = messages
        return "가짜 답변"

    monkeypatch.setattr("aid.reply.extract_directions", fake_extract_directions)
    monkeypatch.setattr("aid.reply.generate_reply", fake_generate_reply)

    history = [
        {"role": "user", "content": "이전 질문"},
        {"role": "assistant", "content": "이전 답변"},
        {"role": "user", "content": "새 질문"},
    ]
    extraction_history = history[-1:]

    make_reply(history, extraction_history)

    assert received == {"extract": extraction_history, "chat": history}
