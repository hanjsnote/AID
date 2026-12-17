import pytest

from datetime import datetime, timedelta, timezone
from openai import OpenAIError
from sqlalchemy import select

from aid.db.models import Diagnosis, Message, ReportAnalysis, User
from aid.engine.chat_flow import NO_MATCH_MESSAGE
from aid.messages.router import build_history
from aid.reply import DiagnosisResult, ReplyResult
from aid.usage.limit import (
    CHAT_POINTS,
    LIMIT_MESSAGE,
    LIMIT_POINTS,
    UsageLimitError,
    spend,
    used_points,
)

# 대화 저장·불러오기·삭제 API(/api/messages)를 확인하는 테스트

URL = "/api/messages"
BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def received_histories(monkeypatch):
    """make_reply를 가짜로 바꿔 실제 호출을 막고, 받은 대화 기록을 모아 둠"""
    received = []

    def fake_make_reply(history, extraction_history):
        received.append(list(history))
        return ReplyResult(text="답변", diagnosis=None)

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
    def fake_make_reply(history, extraction_history):
        raise OpenAIError("fail")

    monkeypatch.setattr("aid.messages.router.make_reply", fake_make_reply)

    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 502
    assert all_messages(db_session) == []


# 한도를 다 쓴 사용자의 질문은 429(안내 문구)이고 GPT 호출도 저장도 없는지 확인
def test_post_message_429_when_usage_exceeded(
    logged_in_client, db_session, received_histories, monkeypatch
):
    monkeypatch.setattr("aid.usage.limit.now", lambda: 1000.0)
    spend(get_user(db_session, "tester").id, LIMIT_POINTS)

    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 429
    assert response.json()["detail"] == LIMIT_MESSAGE.format(minutes=60)
    assert received_histories == []
    assert all_messages(db_session) == []


# 성공하면 5점이 차감되어, 이후 95점까지만 더 쓸 수 있는지 확인
def test_post_message_spends_chat_points(logged_in_client, db_session):
    user_id = get_user(db_session, "tester").id

    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 201
    assert used_points(user_id) == CHAT_POINTS
    spend(user_id, LIMIT_POINTS - CHAT_POINTS)
    with pytest.raises(UsageLimitError):
        spend(user_id, 5)


# GPT가 실패해 502여도 차감한 5점은 그대로인지 확인
def test_post_message_502_keeps_points(logged_in_client, db_session, monkeypatch):
    def fake_make_reply(history, extraction_history):
        raise OpenAIError("fail")

    monkeypatch.setattr("aid.messages.router.make_reply", fake_make_reply)

    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 502
    assert used_points(get_user(db_session, "tester").id) == CHAT_POINTS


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


def all_diagnoses(db_session):
    """DB의 모든 진단 기록을 가져옴"""
    return db_session.scalars(select(Diagnosis)).all()


def use_diagnosis_reply(monkeypatch):
    """make_reply가 진단이 담긴 답변을 돌려주게 바꿈"""
    diagnosis = DiagnosisResult(pattern_id="T-0001", directions={"클릭수": "↑ 상승"})
    monkeypatch.setattr(
        "aid.messages.router.make_reply",
        lambda history, extraction_history: ReplyResult(text="진단 답변", diagnosis=diagnosis),
    )


# 진단 답변을 받는 질문을 보내면 답변 id가 연결된 진단 1행이 저장되는지 확인
def test_post_message_saves_diagnosis_when_matched(logged_in_client, db_session, monkeypatch):
    use_diagnosis_reply(monkeypatch)

    response = logged_in_client.post(URL, json={"content": "지표 질문"})

    assert response.status_code == 201
    assert set(response.json()) == {"userMessage", "assistantMessage"}

    saved = all_diagnoses(db_session)
    assert len(saved) == 1
    assert saved[0].user_id == get_user(db_session, "tester").id
    assert saved[0].message_id == response.json()["assistantMessage"]["id"]
    assert saved[0].pattern_id == "T-0001"
    assert saved[0].directions == {"클릭수": "↑ 상승"}
    assert saved[0].source == "chat"
    assert saved[0].recorded_at is None


# 진단이 없는 답변이면 진단이 저장되지 않는지 확인
def test_post_message_saves_no_diagnosis_for_plain_reply(logged_in_client, db_session):
    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 201
    assert all_diagnoses(db_session) == []


# GPT 호출이 실패하면 502이고 메시지와 진단이 모두 저장되지 않는지 확인
def test_post_message_saves_nothing_on_openai_error(logged_in_client, db_session, monkeypatch):
    def fake_make_reply(history, extraction_history):
        raise OpenAIError("fail")

    monkeypatch.setattr("aid.messages.router.make_reply", fake_make_reply)

    response = logged_in_client.post(URL, json={"content": "지표 질문"})

    assert response.status_code == 502
    assert all_messages(db_session) == []
    assert all_diagnoses(db_session) == []


# 진단 답변을 저장한 뒤 대화를 지우면 진단은 남고 message_id만 비는지 확인
def test_delete_messages_keeps_posted_diagnosis(logged_in_client, db_session, monkeypatch):
    use_diagnosis_reply(monkeypatch)
    logged_in_client.post(URL, json={"content": "지표 질문"})

    response = logged_in_client.delete(URL)

    assert response.status_code == 204
    db_session.expire_all()
    saved = all_diagnoses(db_session)
    assert len(saved) == 1
    assert saved[0].message_id is None


def add_diagnosis(db_session, message, recorded_at=None):
    """메시지에 연결된 진단을 저장하고 돌려줌"""
    diagnosis = Diagnosis(
        user_id=message.user_id,
        message_id=message.id,
        pattern_id="T-0001",
        directions={},
        source="chat",
        recorded_at=recorded_at,
    )
    db_session.add(diagnosis)
    db_session.commit()
    return diagnosis


# 실행 목록에 없는 진단 답변이면 diagnosis에 진단 id와 recorded false가 오는지 확인
def test_get_messages_diagnosis_unrecorded(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    add_messages(db_session, tester, ["지표 질문"])
    answer = add_messages(db_session, tester, ["진단 답변"], role="assistant")[0]
    diagnosis = add_diagnosis(db_session, answer)

    response = logged_in_client.get(URL)

    assert response.status_code == 200
    assert [m["diagnosis"] for m in response.json()] == [
        None,
        {"id": diagnosis.id, "recorded": False},
    ]


# 실행 목록에 추가된 진단 답변이면 recorded가 true인지 확인
def test_get_messages_diagnosis_recorded(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    add_messages(db_session, tester, ["지표 질문"])
    answer = add_messages(db_session, tester, ["진단 답변"], role="assistant")[0]
    diagnosis = add_diagnosis(db_session, answer, recorded_at=BASE_TIME)

    response = logged_in_client.get(URL)

    assert response.status_code == 200
    assert response.json()[1]["diagnosis"] == {"id": diagnosis.id, "recorded": True}


# 진단이 없는 일반 답변은 diagnosis가 null인지 확인
def test_get_messages_plain_answer_no_diagnosis(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    add_messages(db_session, tester, ["안녕"])
    add_messages(db_session, tester, ["답변"], role="assistant")

    response = logged_in_client.get(URL)

    assert response.status_code == 200
    assert [m["diagnosis"] for m in response.json()] == [None, None]


# 진단 답변을 보내면 응답에 방금 저장한 진단 id와 recorded false가 오는지 확인
def test_post_message_returns_diagnosis_info(logged_in_client, db_session, monkeypatch):
    use_diagnosis_reply(monkeypatch)

    response = logged_in_client.post(URL, json={"content": "지표 질문"})

    assert response.status_code == 201
    body = response.json()
    [saved] = all_diagnoses(db_session)
    assert body["assistantMessage"]["diagnosis"] == {"id": saved.id, "recorded": False}
    assert body["userMessage"]["diagnosis"] is None


# 일반 대화 답변이면 응답의 diagnosis가 null인지 확인
def test_post_message_plain_answer_no_diagnosis(logged_in_client):
    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 201
    body = response.json()
    assert body["userMessage"]["diagnosis"] is None
    assert body["assistantMessage"]["diagnosis"] is None


def add_turns(db_session, user, turns):
    """(역할, 내용) 순서대로 메시지를 저장함. 역할이 diagnosis면 진단이 연결된 답변으로 저장"""
    for role, content in turns:
        if role == "diagnosis":
            [answer] = add_messages(db_session, user, [content], role="assistant")
            add_diagnosis(db_session, answer)
        else:
            add_messages(db_session, user, [content], role=role)


def contents_of(history):
    """기록에서 내용만 순서대로 뽑음"""
    return [message["content"] for message in history]


# 진단 결과 답변이 없으면 추출용 기록이 대화용 기록과 같은지 확인
def test_build_history_no_diagnosis_same(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_turns(db_session, user, [
        ("user", "질문1"),
        ("assistant", "되묻기1"),
        ("user", "질문2"),
        ("assistant", "되묻기2"),
    ])

    history, extraction_history = build_history(db_session, user.id, "새 질문")

    assert extraction_history == history


# 매칭된 진단 답변 뒤부터만 추출용 기록에 들어가는지 확인
def test_build_history_cuts_after_matched(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_turns(db_session, user, [
        ("user", "질문1"),
        ("diagnosis", "진단 답변"),
        ("user", "질문2"),
        ("assistant", "되묻기"),
    ])

    _, extraction_history = build_history(db_session, user.id, "새 질문")

    assert contents_of(extraction_history) == ["질문2", "되묻기", "새 질문"]


# "패턴표에 없는 조합" 답변 뒤부터만 들어가는지 확인
def test_build_history_cuts_after_no_match(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_turns(db_session, user, [
        ("user", "질문1"),
        ("assistant", NO_MATCH_MESSAGE + "\n\n이해한 지표:\n- 클릭수: ↑ 상승"),
    ])

    _, extraction_history = build_history(db_session, user.id, "새 질문")

    assert contents_of(extraction_history) == ["새 질문"]


# 되묻기·보류 답변은 끝 지점이 아니라 합치기가 유지되는지 확인
def test_build_history_keeps_ask_and_hold(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_turns(db_session, user, [
        ("user", "질문1"),
        ("assistant", "진단에 필요한 지표가 빠졌어요: CPM."),
        ("user", "질문2"),
        ("assistant", "변동이 없는 지표가 있어 진단을 보류했어요: CPM."),
    ])

    _, extraction_history = build_history(db_session, user.id, "새 질문")

    assert contents_of(extraction_history) == [
        "질문1",
        "진단에 필요한 지표가 빠졌어요: CPM.",
        "질문2",
        "변동이 없는 지표가 있어 진단을 보류했어요: CPM.",
        "새 질문",
    ]


# 진단이 여러 개면 마지막 진단 뒤부터인지 확인
def test_build_history_cuts_after_last_diagnosis(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_turns(db_session, user, [
        ("user", "질문1"),
        ("diagnosis", "진단 답변1"),
        ("user", "질문2"),
        ("diagnosis", "진단 답변2"),
        ("user", "질문3"),
    ])

    _, extraction_history = build_history(db_session, user.id, "새 질문")

    assert contents_of(extraction_history) == ["질문3", "새 질문"]


# 진단 뒤에도 대화용 기록은 최근 19개 + 새 질문 그대로인지 확인
def test_build_history_chat_keeps_full(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_turns(db_session, user, [
        ("user", "질문1"),
        ("diagnosis", "진단 답변"),
        ("user", "질문2"),
    ])

    history, _ = build_history(db_session, user.id, "새 질문")

    assert contents_of(history) == ["질문1", "진단 답변", "질문2", "새 질문"]


# 채팅 메시지를 보내고, 질문·답변 응답의 report가 모두 None인지 확인
def test_post_message_response_has_null_report(logged_in_client):
    response = logged_in_client.post(URL, json={"content": "안녕"})

    assert response.status_code == 201
    body = response.json()
    assert body["userMessage"]["report"] is None
    assert body["assistantMessage"]["report"] is None


def add_report_message(db_session, user, diagnosis_count=2):
    """실제 업로드가 만드는 모양의 보고서 메시지(질문+답변+진단 N개+분석 결과)를 저장하고 (진단1, 진단2, 답변)을 돌려줌
    진단이 2개보다 적으면 그만큼만 돌려줌 (진단 0개면 빈 카드 목록)"""
    add_messages(db_session, user, ["📎 report.xlsx"])
    [answer] = add_messages(db_session, user, ["보고서 요약"], role="assistant")
    diagnoses = [
        Diagnosis(
            user_id=user.id,
            message_id=answer.id,
            pattern_id="T-0001",
            directions={},
            source="report",
        )
        for _ in range(diagnosis_count)
    ]
    db_session.add_all(diagnoses)
    db_session.commit()
    db_session.add(
        ReportAnalysis(
            user_id=user.id,
            message_id=answer.id,
            file_name="report.xlsx",
            payload={
                "version": 1,
                "cards": [{"diagnosisId": d.id} for d in diagnoses] + [{"diagnosisId": None}],
            },
        )
    )
    db_session.commit()
    return (*diagnoses, answer)


# 진단이 여러 개인 보고서 메시지가 한 번만 나오는지 확인
def test_get_messages_report_message_appears_once(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    add_report_message(db_session, tester)

    body = logged_in_client.get(URL).json()

    assert [m["role"] for m in body] == ["user", "assistant"]
    assert len({m["id"] for m in body}) == 2


# 보고서 메시지에 report가 붙고 diagnosis는 null인지 확인
def test_get_messages_report_message_has_report(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    add_report_message(db_session, tester)

    user_message, assistant = logged_in_client.get(URL).json()

    assert assistant["diagnosis"] is None
    assert [card["recorded"] for card in assistant["report"]["cards"]] == [False, False, False]
    assert user_message["report"] is None


# 실행 목록에 추가한 카드만 recorded가 true인지 확인
def test_get_messages_report_card_recorded_after_record(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    first, _, _ = add_report_message(db_session, tester)

    recorded = logged_in_client.post(f"/api/diagnoses/{first.id}/record")
    assert recorded.status_code == 204

    assistant = logged_in_client.get(URL).json()[1]
    assert [card["recorded"] for card in assistant["report"]["cards"]] == [True, False, False]


# 채팅 진단은 기존대로 나오고 보고서 답변의 diagnosis는 null인지 확인
def test_get_messages_chat_diagnosis_kept_with_report(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    add_messages(db_session, tester, ["지표 질문"])
    chat_answer = add_messages(db_session, tester, ["진단 답변"], role="assistant")[0]
    chat_diagnosis = add_diagnosis(db_session, chat_answer)
    add_report_message(db_session, tester)

    body = logged_in_client.get(URL).json()

    assert len(body) == 4
    assert body[1]["diagnosis"] == {"id": chat_diagnosis.id, "recorded": False}
    assert body[1]["report"] is None
    assert body[3]["diagnosis"] is None
    assert body[3]["report"] is not None


# 다른 사용자의 보고서 메시지는 내 목록에 나오지 않는지 확인
def test_get_messages_hides_other_users_report(logged_in_client, create_user, db_session):
    other = create_user("other", "test1234")
    add_report_message(db_session, other)

    assert logged_in_client.get(URL).json() == []


# GET 뒤에도 DB의 payload 카드에는 recorded 키가 없는지 확인
def test_get_messages_keeps_stored_payload(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    add_report_message(db_session, tester)

    logged_in_client.get(URL)

    db_session.expire_all()
    saved = db_session.scalar(select(ReportAnalysis))
    assert all("recorded" not in card for card in saved.payload["cards"])


# 보고서 메시지(진단 2개)가 있는 대화를 지우면 분석 행은 사라지고 진단은 message_id만 None으로 남는지 확인
def test_delete_messages_deletes_report_analyses(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    add_report_message(db_session, tester)

    assert logged_in_client.delete(URL).status_code == 204

    db_session.expire_all()
    assert db_session.scalars(select(ReportAnalysis)).all() == []
    diagnoses = db_session.scalars(select(Diagnosis)).all()
    assert len(diagnoses) == 2
    assert all(d.message_id is None for d in diagnoses)


# 다른 사용자의 보고서 분석 행은 내가 대화를 지워도 남는지 확인
def test_delete_messages_keeps_other_users_report_analyses(
    logged_in_client, create_user, db_session
):
    other = create_user("other", "test1234")
    tester = get_user(db_session, "tester")
    add_report_message(db_session, other)
    add_report_message(db_session, tester)

    assert logged_in_client.delete(URL).status_code == 204

    db_session.expire_all()
    remaining = db_session.scalars(select(ReportAnalysis)).all()
    assert [row.user_id for row in remaining] == [other.id]


# 실행 목록에 올린 보고서 진단이 대화 삭제 뒤에도 남고 messageId가 None인지 확인
def test_delete_messages_keeps_recorded_report_diagnosis(logged_in_client, db_session):
    tester = get_user(db_session, "tester")
    first, _, _ = add_report_message(db_session, tester)
    assert logged_in_client.post(f"/api/diagnoses/{first.id}/record").status_code == 204

    assert logged_in_client.delete(URL).status_code == 204

    items = logged_in_client.get("/api/diagnoses?feedback=pending").json()
    assert [item["id"] for item in items] == [first.id]
    assert items[0]["messageId"] is None


def add_report_conversation(db_session, user, diagnosis_count):
    """되묻기 중이던 대화 뒤에 보고서 메시지를 붙여 저장함"""
    add_turns(db_session, user, [("user", "노출 올랐어"), ("assistant", "되묻기")])
    add_report_message(db_session, user, diagnosis_count=diagnosis_count)


# 진단 0건 보고서 결과도 끝 지점이라 추출용 기록이 새 질문 하나뿐인지 확인
def test_build_history_report_without_diagnosis_is_end_point(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_report_conversation(db_session, user, 0)

    _, extraction_history = build_history(db_session, user.id, "클릭 내렸어")

    assert contents_of(extraction_history) == ["클릭 내렸어"]


# 진단이 있는 보고서 결과도 끝 지점이라 추출용 기록이 새 질문 하나뿐인지 확인
def test_build_history_report_with_diagnosis_is_end_point(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_report_conversation(db_session, user, 2)

    _, extraction_history = build_history(db_session, user.id, "클릭 내렸어")

    assert contents_of(extraction_history) == ["클릭 내렸어"]


# 일반 대화 기록에는 보고서 메시지가 그대로 남는지 확인
def test_build_history_keeps_report_in_general_history(logged_in_client, db_session):
    user = get_user(db_session, "tester")
    add_report_conversation(db_session, user, 0)

    history, _ = build_history(db_session, user.id, "클릭 내렸어")

    assert "📎 report.xlsx" in contents_of(history)
    assert "보고서 요약" in contents_of(history)
