from fastapi.testclient import TestClient

from aid.server import app

client = TestClient(app)


# 보낸 메시지가 그대로 답장으로 돌아오는지 확인
def test_chat_returns_same_message():
    response = client.post("/api/chat", json={"message": "안녕"})

    assert response.status_code == 200
    assert response.json() == {"reply": "안녕"}