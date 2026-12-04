from fastapi.testclient import TestClient
from openai import OpenAIError
from aid.server import app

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



