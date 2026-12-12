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
    reply = make_reply(history)

    assert reply == "가짜 답변"
    assert received == history


# 지표를 일부만 말하면 GPT 대화 대신 빠진 지표를 되묻는지 확인
def test_make_reply_asks_missing_metrics(monkeypatch):
    def fake_extract_directions(client, messages):
        return {"directions": {"클릭수": "↑ 상승"}, "unresolved": [], "conflicts": [], "is_metric_update": True}

    monkeypatch.setattr("aid.reply.OpenAI", lambda: None)
    monkeypatch.setattr("aid.reply.extract_directions", fake_extract_directions)

    reply = make_reply(HISTORY)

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

    reply = make_reply(HISTORY)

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

    reply = make_reply(HISTORY)

    assert reply == "가짜 답변"
