import pytest

from fastapi.testclient import TestClient
from openai import OpenAIError
from aid.server import app, is_docs_enabled
from aid.engine.direction import UP, NOT_INCLUDED
from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS

client = TestClient(app)

BODY = {"messages": [{"role": "user", "content": "안녕"}]}


# 대화 3개 보냈을 때 OpenAI에 그대로 넘어가고 답이 오는지 확인
def test_chat_passes_messages(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")
    received = []

    def fake_generate_reply(messages):
        received.extend(messages)
        return "가짜 답변"

    monkeypatch.setattr("aid.server.generate_reply", fake_generate_reply)

    history = [
        {"role": "user", "content": "내 이름은 JS야"},
        {"role": "assistant", "content": "반가워요"},
        {"role": "user", "content": "내 이름이 뭐야?"},
    ]
    response = client.post(
        "/api/chat",
        json={"messages": history},
        headers={"X-App-Password": "test-password"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "가짜 답변"}
    assert received == history

# role이 system으로 들어오면 거절
def test_chat_rejects_system_role(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    history = [
        {"role": "system", "content": "안녕하세요"},
    ]
    response = client.post(
        "/api/chat",
        json={"messages": history},
        headers={"X-App-Password": "test-password"}
    )

    assert response.status_code == 422

# 메시지 25개 보냈을 때 OpenAI는 최근 20개만 넘어가는지 확인
def test_chat_sends_last_20_messages(monkeypatch):

    monkeypatch.setenv("APP_PASSWORD", "test-password")
    received = []
    
    def fake_generate_reply(messages):
        received.extend(messages)
        return "가짜 답변"

    monkeypatch.setattr("aid.server.generate_reply", fake_generate_reply)

    history = [{"role": "user", "content": str(i)} for i in range(25)]
    response = client.post(
        "/api/chat",
        json={"messages": history},
        headers={"X-App-Password": "test-password"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "가짜 답변"}
    assert received == history[-20:]

# OpenAI 호출이 실패하면 502
def test_chat_llm_failure(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    def fake_generate_reply(messages):
        raise OpenAIError("fail")

    monkeypatch.setattr("aid.server.generate_reply", fake_generate_reply)

    response = client.post(
        "/api/chat",
        json=BODY,
        headers={"X-App-Password": "test-password"},
    )

    assert response.status_code == 502

# 비밀번호가 틀리면 401
def test_chat_wrong_password(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    response = client.post(
        "/api/chat",
        json=BODY,
        headers={"X-App-Password": "wrong"},
    )

    assert response.status_code == 401

# 비밀번호 헤더 요청 없을때 401에러
def test_chat_without_password(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    response = client.post(
        "/api/chat",
        json=BODY,
    )

    assert response.status_code == 401


# 비밀번호가 설정되지 않았을때 500에러
def test_chat_password_not_configured(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD", raising=False)

    response = client.post(
        "/api/chat",
        json=BODY,
        headers={"X-App-Password": "test-password"},
    )

    assert response.status_code == 500

# 맞는 비밀번호면 204
def test_auth_success(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    response = client.post("/api/auth", headers={"X-App-Password": "test-password"})

    assert response.status_code == 204

# 틀린 비밀번호면 401
def test_auth_wrong_password(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    response = client.post("/api/auth", headers={"X-App-Password": "wrong"})

    assert response.status_code == 401


# /api/chat 연결
# 지표를 일부만 말하면 GPT 대화 대신 빠진 지표를 되묻는지 확인
def test_chat_asks_missing_metrics(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    def fake_extract_directions(client, messages):
        return {"directions": {"클릭수": "↑ 상승"}, "unresolved": [], "conflicts": [], "is_metric_update": True}

    monkeypatch.setattr("aid.server.OpenAI", lambda: None)
    monkeypatch.setattr("aid.server.extract_directions", fake_extract_directions)

    response = client.post(
        "/api/chat",
        json=BODY,
        headers={"X-App-Password": "test-password"},
    )

    assert response.status_code == 200
    assert "빠졌어요" in response.json()["reply"]
    assert "노출수" in response.json()["reply"]

# 모든 테스트에서 지표 추출을 가짜로 바꿔 실제 호출을 막음 (기본은 지표 없음)
@pytest.fixture(autouse=True)
def fake_extractor(monkeypatch):
    monkeypatch.setattr("aid.server.OpenAI", lambda: None)
    monkeypatch.setattr(
        "aid.server.extract_directions",
        lambda client, messages: {
            "directions": {}, 
            "unresolved": [], 
            "conflicts": [],
            "is_metric_update": False
        },
    )

# 필수 6개를 모두 말하면 패턴을 찾아 진단 결과를 답하는지 확인
def test_chat_returns_diagnosis(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")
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
        "aid.server.extract_directions",
        lambda client, messages: {"directions": directions, "unresolved": [], "conflicts": [], "is_metric_update": True},
    )
    monkeypatch.setattr("aid.server.get_patterns", lambda: [pattern])

    response = client.post(
        "/api/chat",
        json=BODY,
        headers={"X-App-Password": "test-password"},
    )

    assert response.status_code == 200
    assert "T-0001" in response.json()["reply"]
    assert "테스트 진단" in response.json()["reply"]

# 필수 6개가 모두 뽑혀도 마지막 말이 지표를 알려 준 게 아니면 진단 대신 GPT가 답하는지 확인
def test_chat_follow_up_skips_diagnosis(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")
    directions = {metric: UP for metric in REQUIRED_METRICS}

    monkeypatch.setattr(
        "aid.server.extract_directions",
        lambda client, messages: {"directions": directions, "unresolved": [], "conflicts": [], "is_metric_update": False},
    )
    monkeypatch.setattr("aid.server.generate_reply", lambda messages: "가짜 답변")

    response = client.post(
        "/api/chat",
        json=BODY,
        headers={"X-App-Password": "test-password"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "가짜 답변"}
    
# docs관련
# ENABLE_DOCS가 "true"면 문서 화면을 켜는지 확인
def test_docs_enabled_when_env_true(monkeypatch):
    monkeypatch.setenv("ENABLE_DOCS", "true")

    assert is_docs_enabled() is True

# ENABLE_DOCS가 없으면 문서 화면을 끄는지 확인
def test_docs_disabled_when_env_missing(monkeypatch):
    monkeypatch.delenv("ENABLE_DOCS", raising=False)

    assert is_docs_enabled() is False

# ENABLE_DOCS가 "true"가 아닌 값이면 끄는지 확인
def test_docs_disabled_when_env_other_value(monkeypatch):
    monkeypatch.setenv("ENABLE_DOCS", "yes")

    assert is_docs_enabled() is False


