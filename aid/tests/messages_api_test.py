import pytest

from datetime import datetime, timedelta, timezone
from openai import OpenAIError
from sqlalchemy import select

from aid.db.models import Diagnosis, Message, User

# 대화 저장·불러오기·삭제 API(/api/messages)를 확인하는 테스트

URL = "/api/messages"
BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def received_histories(monkeypatch):
    """make_reply를 가짜로 바꿔 실제 호출을 막고, 받은 대화 기록을 모아 둠"""
    received = []

    def fake_make_reply(history):
        received.append(list(history))
        return "답변"

    monkeypatch.setattr("aid.messages.router.make_reply", fake_make_reply)
    return received


def get_user(db_session, username):
    """아이디로 사용자를 찾음"""
    return db_session.scalar(select(User).where(User.username == username))


def add_messages(db_session, user, contents, role="user"):
    """사용자의 메시지를 1초 간격의 시각으로 저장하고 돌려줌"""
    start = len(db_session.scalars(select(Message)).all())
    messages = [
        Message(
            user_id=user.id,
            role=role,
            content=content,
            created_at=BASE_TIME + timedelta(seconds=start + index),
        )
        for index, content in enumerate(contents)
    ]
    db_session.add_all(messages)
    db_session.commit()
    return messages


def all_messages(db_session):
    """DB의 모든 메시지를 id 순으로 가져옴"""
    return db_session.scalars(select(Message).order_by(Message.id)).all()


# 로그인 안 한 client로 GET하면 401인지 확인
def test_get_messages_requires_login(api_client):
    response = api_client.get(URL)

    assert response.status_code == 401


# 로그인 안 한 client로 POST하면 401인지 확인
def test_post_message_requires_login(api_client):
    response = api_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 401


# 로그인 안 한 client로 DELETE하면 401인지 확인
def test_delete_messages_requires_login(api_client):
    response = api_client.delete(URL)

    assert response.status_code == 401


# 로그인 후 대화가 없으면 빈 배열이 오는지 확인
def test_get_messages_empty(logged_in_client):
    response = logged_in_client.get(URL)

    assert response.status_code == 200
    assert response.json() == []


# 질문을 보내면 질문·답변 2개가 저장되는지 확인
def test_post_message_saves_question_and_answer(logged_in_client, db_session):
    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 201
    body = response.json()
    assert body["userMessage"]["content"] == "안녕"
    assert body["assistantMessage"]["content"] == "답변"
    assert body["userMessage"]["createdAt"].endswith("Z")

    saved = all_messages(db_session)
    tester = get_user(db_session, "tester")
    assert [(m.user_id, m.role, m.content) for m in saved] == [
        (tester.id, "user", "안녕"),
        (tester.id, "assistant", "답변"),
    ]


# 2번 보낸 뒤 GET하면 4개가 user/assistant 순서로 오는지 확인
def test_post_message_then_get_returns_in_order(logged_in_client):
    logged_in_client.post(URL, json={"content": "첫 질문"})
    logged_in_client.post(URL, json={"content": "둘째 질문"})

    response = logged_in_client.get(URL)

    assert response.status_code == 200
    assert [(m["role"], m["content"]) for m in response.json()] == [
        ("user", "첫 질문"),
        ("assistant", "답변"),
        ("user", "둘째 질문"),
        ("assistant", "답변"),
    ]


# 공백만 보내면 422이고 저장하지 않는지 확인
def test_post_message_rejects_blank(logged_in_client, db_session):
    response = logged_in_client.post(URL, json={"content": "   "})

    assert response.status_code == 422
    assert all_messages(db_session) == []


# 8001자 질문은 422이고 저장하지 않는지 확인
def test_post_message_rejects_too_long(logged_in_client, db_session):
    response = logged_in_client.post(URL, json={"content": "a" * 8001})

    assert response.status_code == 422
    assert all_messages(db_session) == []


# 25개가 저장돼 있으면 LLM에는 최근 19개 + 새 질문만 넘어가는지 확인
def test_post_message_uses_recent_20(logged_in_client, db_session, received_histories):
    add_messages(db_session, get_user(db_session, "tester"), [str(i) for i in range(25)])

    logged_in_client.post(URL, json={"content": "새 질문"})

    contents = [m["content"] for m in received_histories[0]]
    assert contents == [str(i) for i in range(6, 25)] + ["새 질문"]


# 다른 사용자 대화가 LLM 기록에 섞이지 않는지 확인
def test_post_message_history_excludes_others(
    logged_in_client, create_user, db_session, received_histories
):
    other = create_user("other", "test1234")
    add_messages(db_session, other, ["남의 말 1", "남의 말 2", "남의 말 3"])

    logged_in_client.post(URL, json={"content": "내 질문"})

    assert received_histories[0] == [{"role": "user", "content": "내 질문"}]


# 9000자 이전 답변은 앞 8000자만 LLM에 넘어가는지 확인
def test_post_message_truncates_long_answer_in_history(
    logged_in_client, db_session, received_histories
):
    add_messages(db_session, get_user(db_session, "tester"), ["a" * 9000], role="assistant")

    logged_in_client.post(URL, json={"content": "새 질문"})

    assert len(received_histories[0][0]["content"]) == 8000


# 답변 생성이 실패하면 502이고 질문도 저장되지 않는지 확인
def test_post_message_not_saved_when_reply_fails(logged_in_client, db_session, monkeypatch):
    def fake_make_reply(history):
        raise OpenAIError("fail")

    monkeypatch.setattr("aid.messages.router.make_reply", fake_make_reply)

    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 502
    assert all_messages(db_session) == []


# 다른 사용자 대화는 목록에 안 나오는지 확인
def test_get_messages_returns_only_mine(logged_in_client, create_user, db_session):
    other = create_user("other", "test1234")
    add_messages(db_session, other, ["남의 말"])
    add_messages(db_session, get_user(db_session, "tester"), ["내 말"])

    response = logged_in_client.get(URL)

    assert [m["content"] for m in response.json()] == ["내 말"]


# 삭제하면 내 대화만 지워지는지 확인
def test_delete_messages_deletes_only_mine(logged_in_client, create_user, db_session):
    other = create_user("other", "test1234")
    add_messages(db_session, other, ["남의 말"])
    add_messages(db_session, get_user(db_session, "tester"), ["내 말 1", "내 말 2"])

    response = logged_in_client.delete(URL)

    assert response.status_code == 204
    assert [m.content for m in all_messages(db_session)] == ["남의 말"]


# 대화를 지워도 진단 기록은 남고 연결(message_id)만 끊기는지 확인
def test_delete_messages_keeps_diagnosis(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    message = add_messages(db_session, tester, ["내 말"])[0]
    diagnosis = Diagnosis(
        user_id=tester.id,
        message_id=message.id,
        pattern_id="T-0001",
        directions={},
        source="chat",
    )
    db_session.add(diagnosis)
    db_session.commit()
    diagnosis_id = diagnosis.id

    response = logged_in_client.delete(URL)

    assert response.status_code == 204
    db_session.expire_all()
    saved = db_session.get(Diagnosis, diagnosis_id)
    assert saved is not None
    assert saved.message_id is None
