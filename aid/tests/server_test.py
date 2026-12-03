from fastapi.testclient import TestClient

from aid.server import app

client = TestClient(app)


# 보낸 메시지가 그대로 답장으로 돌아오는지 확인
def test_chat_returns_same_message(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    response = client.post(
        "/api/chat",
        json={"message": "안녕"},
        headers={"X-App-Password": "test-password"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "안녕"}

# 비밀번호가 틀리면 401
def test_chat_wrong_password(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    response = client.post(
        "/api/chat",
        json={"message": "안녕"},
        headers={"X-App-Password": "wrong"},
    )

    assert response.status_code == 401

# 비밀번호 헤더 요청 없을때 401에러
def test_chat_without_password(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-password")

    response = client.post(
        "/api/chat",
        json={"message": "안녕"},
    )

    assert response.status_code == 401


# 비밀번호가 설정되지 않았을때 500에러
def test_chat_password_not_configured(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD", raising=False)

    response = client.post(
        "/api/chat",
        json={"message": "안녕"},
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
