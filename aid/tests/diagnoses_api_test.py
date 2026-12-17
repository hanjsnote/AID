from datetime import datetime, timezone

import pytest

from sqlalchemy import select

from aid.db.models import Diagnosis, Feedback, Message, ReportAnalysis, User, now_utc

# 진단을 실행 목록에 추가하고 빼는 API(/api/diagnoses/{id}/record),
# 효과를 선택하고 되돌리는 API(/api/diagnoses/{id}/feedback),
# 실행 목록을 조회하는 API(/api/diagnoses)를 확인하는 테스트

PATTERN_ID = "T-0001"


def record_url(diagnosis_id):
    """진단 1건의 실행 목록 API 주소를 만듦"""
    return f"/api/diagnoses/{diagnosis_id}/record"


def get_user(db_session, username):
    """아이디로 사용자를 찾음"""
    return db_session.scalar(select(User).where(User.username == username))


def add_diagnosis(db_session, user, recorded=False, source="chat"):
    """사용자의 진단을 저장하고 돌려줌 (recorded=True면 실행 목록에 있는 상태, source는 진단 출처)"""
    diagnosis = Diagnosis(
        user_id=user.id,
        pattern_id=PATTERN_ID,
        directions={},
        source=source,
        recorded_at=now_utc() if recorded else None,
    )
    db_session.add(diagnosis)
    db_session.commit()
    return diagnosis


def add_feedback(db_session, diagnosis):
    """진단에 피드백을 저장함"""
    db_session.add(
        Feedback(diagnosis_id=diagnosis.id, result="effective", user_id=diagnosis.user_id)
    )
    db_session.commit()


def reload(db_session, diagnosis):
    """commit 안 된 변경을 버리고 DB에 저장된 진단을 다시 읽음"""
    diagnosis_id = diagnosis.id
    db_session.rollback()
    return db_session.get(Diagnosis, diagnosis_id)


def all_feedbacks(db_session):
    """DB의 모든 피드백을 가져옴"""
    return db_session.scalars(select(Feedback)).all()


@pytest.fixture
def tester(logged_in_client, db_session):
    """로그인해 있는 직원 본인"""
    return get_user(db_session, "tester")


@pytest.fixture
def other(create_user):
    """로그인하지 않은 다른 직원"""
    return create_user("other", "test1234")


# 직원이 자기 미기록 진단을 실행 목록에 추가하면 recorded_at이 채워지는지 확인
def test_record_diagnosis_sets_recorded_at(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester)

    response = logged_in_client.post(record_url(diagnosis.id))

    assert response.status_code == 204
    assert reload(db_session, diagnosis).recorded_at is not None


# 로그인 없이 추가하면 401인지 확인
def test_record_diagnosis_requires_login(api_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other)

    response = api_client.post(record_url(diagnosis.id))

    assert response.status_code == 401


# 없는 진단 id면 404인지 확인
def test_record_missing_diagnosis_returns_404(logged_in_client):
    response = logged_in_client.post(record_url(9999))

    assert response.status_code == 404


# 직원이 남의 진단을 추가하면 404이고 그대로인지 확인
def test_record_other_staff_diagnosis_returns_404(logged_in_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other)

    response = logged_in_client.post(record_url(diagnosis.id))

    assert response.status_code == 404
    assert reload(db_session, diagnosis).recorded_at is None


# 이미 실행 목록에 있는 진단을 다시 추가하면 409인지 확인
def test_record_already_recorded_returns_409(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)

    response = logged_in_client.post(record_url(diagnosis.id))

    assert response.status_code == 409
    assert response.json()["detail"] == "이미 실행 목록에 있는 진단이에요"


# 효과 확인 전인 같은 패턴 진단이 있어도 다른 진단은 실행 목록에 추가되는지 확인
def test_record_same_pattern_pending_allowed(logged_in_client, db_session, tester):
    add_diagnosis(db_session, tester, recorded=True)
    diagnosis = add_diagnosis(db_session, tester)

    response = logged_in_client.post(record_url(diagnosis.id))

    assert response.status_code == 204
    assert reload(db_session, diagnosis).recorded_at is not None


# 같은 패턴이라도 피드백이 끝났으면 추가되는지 확인
def test_record_same_pattern_after_feedback_succeeds(logged_in_client, db_session, tester):
    add_feedback(db_session, add_diagnosis(db_session, tester, recorded=True))
    diagnosis = add_diagnosis(db_session, tester)

    response = logged_in_client.post(record_url(diagnosis.id))

    assert response.status_code == 204
    assert reload(db_session, diagnosis).recorded_at is not None


# 다른 사용자의 같은 패턴은 막지 않는지 확인
def test_record_same_pattern_of_other_user_succeeds(logged_in_client, db_session, tester, other):
    add_diagnosis(db_session, other, recorded=True)
    diagnosis = add_diagnosis(db_session, tester)

    response = logged_in_client.post(record_url(diagnosis.id))

    assert response.status_code == 204
    assert reload(db_session, diagnosis).recorded_at is not None


# 마스터가 남의 미기록 진단을 추가하면 404인지 확인
def test_master_record_other_unrecorded_returns_404(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other)

    response = master_client.post(record_url(diagnosis.id))

    assert response.status_code == 404
    assert reload(db_session, diagnosis).recorded_at is None


# 마스터가 본인의 미기록 진단을 실행 목록에 추가할 수 있는지 확인
def test_master_record_own_diagnosis(master_client, db_session):
    diagnosis = add_diagnosis(db_session, get_user(db_session, "boss"))

    response = master_client.post(record_url(diagnosis.id))

    assert response.status_code == 204
    assert reload(db_session, diagnosis).recorded_at is not None


# 직원이 피드백 전인 자기 진단을 빼면 recorded_at이 비워지는지 확인
def test_cancel_record_clears_recorded_at(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)

    response = logged_in_client.delete(record_url(diagnosis.id))

    assert response.status_code == 204
    assert reload(db_session, diagnosis).recorded_at is None


# 로그인 없이 빼면 401인지 확인
def test_cancel_record_requires_login(api_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)

    response = api_client.delete(record_url(diagnosis.id))

    assert response.status_code == 401
    assert reload(db_session, diagnosis).recorded_at is not None


# 실행 목록에 없는 진단을 빼면 409인지 확인
def test_cancel_unrecorded_returns_409(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester)

    response = logged_in_client.delete(record_url(diagnosis.id))

    assert response.status_code == 409
    assert response.json()["detail"] == "실행 목록에 없는 진단이에요"


# 직원이 피드백 끝난 자기 진단을 빼면 409이고 아무것도 안 바뀌는지 확인
def test_staff_cancel_with_feedback_returns_409(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)
    add_feedback(db_session, diagnosis)

    response = logged_in_client.delete(record_url(diagnosis.id))

    assert response.status_code == 409
    assert response.json()["detail"] == "이미 효과 확인이 끝난 진단이에요"
    assert reload(db_session, diagnosis).recorded_at is not None
    assert len(all_feedbacks(db_session)) == 1


# 직원이 남의 기록된 진단을 빼면 404인지 확인
def test_staff_cancel_other_staff_returns_404(logged_in_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)

    response = logged_in_client.delete(record_url(diagnosis.id))

    assert response.status_code == 404
    assert reload(db_session, diagnosis).recorded_at is not None


# 마스터가 피드백 있는 직원 진단을 빼면 피드백도 같이 삭제되는지 확인
def test_master_cancel_deletes_feedback(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)
    add_feedback(db_session, diagnosis)

    response = master_client.delete(record_url(diagnosis.id))

    assert response.status_code == 204
    assert reload(db_session, diagnosis).recorded_at is None
    assert all_feedbacks(db_session) == []


# 마스터가 남의 미기록 진단을 빼면 404인지 확인
def test_master_cancel_other_unrecorded_returns_404(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other)

    response = master_client.delete(record_url(diagnosis.id))

    assert response.status_code == 404


def feedback_url(diagnosis_id):
    """진단 1건의 효과 선택 API 주소를 만듦"""
    return f"/api/diagnoses/{diagnosis_id}/feedback"


# 직원이 자기 실행 목록 진단에 효과를 선택하면 저장되는지 확인
def test_feedback_on_own_recorded_returns_201(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)

    response = logged_in_client.post(feedback_url(diagnosis.id), json={"result": "effective"})

    assert response.status_code == 201
    body = response.json()
    assert body["result"] == "effective"
    assert body["username"] == "tester"
    assert body["createdAt"].endswith("Z")
    assert [feedback.user_id for feedback in all_feedbacks(db_session)] == [tester.id]


# 로그인 없이 선택하면 401인지 확인
def test_feedback_requires_login(api_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)

    response = api_client.post(feedback_url(diagnosis.id), json={"result": "effective"})

    assert response.status_code == 401


# 허용되지 않은 결과 값이면 422인지 확인
def test_feedback_invalid_result_returns_422(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)

    response = logged_in_client.post(feedback_url(diagnosis.id), json={"result": "good"})

    assert response.status_code == 422
    assert all_feedbacks(db_session) == []


# 실행 목록에 없는 진단에 선택하면 409인지 확인
def test_feedback_on_unrecorded_returns_409(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester)

    response = logged_in_client.post(feedback_url(diagnosis.id), json={"result": "effective"})

    assert response.status_code == 409
    assert response.json()["detail"] == "실행 목록에 없는 진단이에요"
    assert all_feedbacks(db_session) == []


# 직원이 남의 진단에 선택하면 404인지 확인
def test_feedback_on_other_staff_returns_404(logged_in_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)

    response = logged_in_client.post(feedback_url(diagnosis.id), json={"result": "effective"})

    assert response.status_code == 404
    assert all_feedbacks(db_session) == []


# 이미 선택한 진단에 다시 선택하면 409이고 처음 결과가 유지되는지 확인
def test_feedback_twice_returns_409(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)
    add_feedback(db_session, diagnosis)

    response = logged_in_client.post(feedback_url(diagnosis.id), json={"result": "not_effective"})

    assert response.status_code == 409
    assert response.json()["detail"] == "이미 효과를 선택한 진단이에요"
    assert [feedback.result for feedback in all_feedbacks(db_session)] == ["effective"]


# 마스터가 직원의 실행 목록 진단에 대신 선택하면 누른 사람이 마스터로 저장되는지 확인
def test_master_feedback_on_staff_recorded_returns_201(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)

    response = master_client.post(feedback_url(diagnosis.id), json={"result": "not_effective"})

    assert response.status_code == 201
    assert response.json()["username"] == "boss"
    master = get_user(db_session, "boss")
    assert [feedback.user_id for feedback in all_feedbacks(db_session)] == [master.id]


# 마스터가 실행 목록에 있는 본인 진단에 효과를 선택할 수 있는지 확인
def test_master_feedback_on_own_recorded(master_client, db_session):
    diagnosis = add_diagnosis(db_session, get_user(db_session, "boss"), recorded=True)

    response = master_client.post(feedback_url(diagnosis.id), json={"result": "effective"})

    assert response.status_code == 201
    assert response.json()["result"] == "effective"
    assert response.json()["username"] == "boss"
    assert len(all_feedbacks(db_session)) == 1


# 마스터가 직원의 미기록 진단에 선택하면 404인지 확인
def test_master_feedback_on_staff_unrecorded_returns_404(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other)

    response = master_client.post(feedback_url(diagnosis.id), json={"result": "effective"})

    assert response.status_code == 404


# 마스터가 되돌리면 피드백만 삭제되고 실행 목록에는 남는지 확인
def test_master_undo_feedback_deletes_row(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)
    add_feedback(db_session, diagnosis)

    response = master_client.delete(feedback_url(diagnosis.id))

    assert response.status_code == 204
    assert reload(db_session, diagnosis).recorded_at is not None
    assert all_feedbacks(db_session) == []


# 직원이 되돌리면 403이고 피드백이 남는지 확인
def test_staff_undo_feedback_returns_403(logged_in_client, db_session, tester):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)
    add_feedback(db_session, diagnosis)

    response = logged_in_client.delete(feedback_url(diagnosis.id))

    assert response.status_code == 403
    assert response.json()["detail"] == "마스터만 되돌릴 수 있어요"
    assert len(all_feedbacks(db_session)) == 1


# 피드백이 없는 진단을 되돌리면 409인지 확인
def test_undo_without_feedback_returns_409(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)

    response = master_client.delete(feedback_url(diagnosis.id))

    assert response.status_code == 409
    assert response.json()["detail"] == "선택된 효과가 없는 진단이에요"


# 마스터가 직원의 미기록 진단을 되돌리면 404인지 확인
def test_master_undo_on_staff_unrecorded_returns_404(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other)

    response = master_client.delete(feedback_url(diagnosis.id))

    assert response.status_code == 404


# 로그인 없이 되돌리면 401인지 확인
def test_undo_feedback_requires_login(api_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)

    response = api_client.delete(feedback_url(diagnosis.id))

    assert response.status_code == 401


# 직원의 효과 있음을 마스터가 되돌리고 효과 없음으로 다시 누르면 새 결과로 저장되는지 확인
def test_master_feedback_again_after_undo(master_client, db_session, other):
    diagnosis = add_diagnosis(db_session, other, recorded=True)
    add_feedback(db_session, diagnosis)

    undo_response = master_client.delete(feedback_url(diagnosis.id))
    response = master_client.post(feedback_url(diagnosis.id), json={"result": "not_effective"})

    assert undo_response.status_code == 204
    assert response.status_code == 201
    master = get_user(db_session, "boss")
    saved = [(feedback.result, feedback.user_id) for feedback in all_feedbacks(db_session)]
    assert saved == [("not_effective", master.id)]


LIST_URL = "/api/diagnoses"
FAKE_PATTERNS = [{"pattern_id": PATTERN_ID, "diagnosis": "테스트 진단 유형"}]


@pytest.fixture
def fake_patterns(monkeypatch):
    """실제 패턴 파일 대신 가짜 패턴표를 쓰게 함"""
    monkeypatch.setattr("aid.diagnoses.router.get_patterns", lambda: FAKE_PATTERNS)


def add_message(db_session, diagnosis):
    """진단 주인의 답변 메시지를 저장해 진단에 연결하고 돌려줌"""
    message = Message(user_id=diagnosis.user_id, role="assistant", content="진단 답변")
    db_session.add(message)
    db_session.commit()
    diagnosis.message_id = message.id
    db_session.commit()
    return message


def listed_ids(response):
    """목록 응답에서 진단 id만 순서대로 뽑음"""
    assert response.status_code == 200
    return [row["id"] for row in response.json()]


# 로그인 없이 조회하면 401인지 확인
def test_list_requires_login(api_client, fake_patterns):
    response = api_client.get(LIST_URL)

    assert response.status_code == 401


# 본인 기록됨·본인 미기록·남의 기록됨을 넣고 직원에게 본인 기록됨만 보이는지 확인
def test_list_staff_sees_only_own_recorded(
    logged_in_client, db_session, tester, other, fake_patterns
):
    mine = add_diagnosis(db_session, tester, recorded=True)
    add_diagnosis(db_session, tester)
    add_diagnosis(db_session, other, recorded=True)

    response = logged_in_client.get(LIST_URL)

    assert listed_ids(response) == [mine.id]


# 여러 사용자의 기록됨·미기록을 넣고 마스터에게 기록된 것만 모두 보이는지 확인
def test_list_master_sees_all_recorded(
    master_client, db_session, create_user, other, fake_patterns
):
    another = create_user("another", "test1234")
    first = add_diagnosis(db_session, other, recorded=True)
    second = add_diagnosis(db_session, another, recorded=True)
    add_diagnosis(db_session, other)
    add_diagnosis(db_session, get_user(db_session, "boss"))

    response = master_client.get(LIST_URL)

    assert sorted(listed_ids(response)) == sorted([first.id, second.id])


# 피드백 없는 것과 있는 것을 넣고 pending이면 없는 것만 보이는지 확인
def test_list_filter_pending(logged_in_client, db_session, tester, fake_patterns):
    pending = add_diagnosis(db_session, tester, recorded=True)
    add_feedback(db_session, add_diagnosis(db_session, tester, recorded=True))

    response = logged_in_client.get(LIST_URL, params={"feedback": "pending"})

    assert listed_ids(response) == [pending.id]


# 피드백 없는 것과 있는 것을 넣고 done이면 있는 것만 보이는지 확인
def test_list_filter_done(logged_in_client, db_session, tester, fake_patterns):
    add_diagnosis(db_session, tester, recorded=True)
    done = add_diagnosis(db_session, tester, recorded=True)
    add_feedback(db_session, done)

    response = logged_in_client.get(LIST_URL, params={"feedback": "done"})

    assert listed_ids(response) == [done.id]


# 허용되지 않은 필터 값을 넣으면 422인지 확인
def test_list_invalid_filter_returns_422(logged_in_client, fake_patterns):
    response = logged_in_client.get(LIST_URL, params={"feedback": "all"})

    assert response.status_code == 422


# 메시지가 연결된 본인 진단을 넣고 행의 기본 필드가 맞는지 확인
def test_list_row_fields(logged_in_client, db_session, tester, fake_patterns):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)
    message = add_message(db_session, diagnosis)

    response = logged_in_client.get(LIST_URL)

    assert response.status_code == 200
    [row] = response.json()
    assert row.pop("createdAt").endswith("Z")
    assert row.pop("recordedAt").endswith("Z")
    assert row == {
        "id": diagnosis.id,
        "username": "tester",
        "userActive": True,
        "isMine": True,
        "patternId": PATTERN_ID,
        "diagnosisType": "테스트 진단 유형",
        "feedback": None,
        "messageId": message.id,
        "source": "chat",
        "unitName": None,
    }


def add_report_analysis(db_session, message, cards):
    """보고서 결과 메시지에 카드 목록을 가진 보고서 분석 결과를 저장함"""
    db_session.add(
        ReportAnalysis(
            user_id=message.user_id,
            message_id=message.id,
            file_name="report.xlsx",
            payload={"cards": cards},
        )
    )
    db_session.commit()


# 보고서 진단 1개와 카드 2장(하나는 진단 없음)을 넣고 행에 출처와 카드 단위 이름이 붙는지 확인
def test_list_report_row_has_unit_name(logged_in_client, db_session, tester, fake_patterns):
    diagnosis = add_diagnosis(db_session, tester, recorded=True, source="report")
    message = add_message(db_session, diagnosis)
    add_report_analysis(
        db_session,
        message,
        [
            {"diagnosisId": diagnosis.id, "unitName": "매체A"},
            {"diagnosisId": None, "unitName": "전체"},
        ],
    )

    response = logged_in_client.get(LIST_URL)

    assert response.status_code == 200
    [row] = response.json()
    assert row["source"] == "report"
    assert row["unitName"] == "매체A"


# 같은 보고서 메시지에 진단 2개와 카드 2장을 넣고 각 행이 자기 카드 이름을 받는지 확인
def test_list_report_rows_map_each_card(logged_in_client, db_session, tester, fake_patterns):
    first = add_diagnosis(db_session, tester, recorded=True, source="report")
    second = add_diagnosis(db_session, tester, recorded=True, source="report")
    message = add_message(db_session, first)
    second.message_id = message.id
    db_session.commit()
    add_report_analysis(
        db_session,
        message,
        [
            {"diagnosisId": first.id, "unitName": "매체A"},
            {"diagnosisId": second.id, "unitName": "매체B"},
        ],
    )

    response = logged_in_client.get(LIST_URL)

    assert response.status_code == 200
    names = {row["id"]: row["unitName"] for row in response.json()}
    assert names == {first.id: "매체A", second.id: "매체B"}


# 메시지 연결이 끊기고 보고서 분석 결과도 없는 보고서 진단은 단위 이름이 null인지 확인
def test_list_report_row_unit_name_null_without_analysis(
    logged_in_client, db_session, tester, fake_patterns
):
    add_diagnosis(db_session, tester, recorded=True, source="report")

    response = logged_in_client.get(LIST_URL)

    assert response.status_code == 200
    [row] = response.json()
    assert row["source"] == "report"
    assert row["unitName"] is None


# 마스터가 누른 피드백을 넣고 결과·누른 사람·시간이 나오는지 확인
def test_list_feedback_shows_presser(master_client, db_session, other, fake_patterns):
    diagnosis = add_diagnosis(db_session, other, recorded=True)
    master = get_user(db_session, "boss")
    db_session.add(Feedback(diagnosis_id=diagnosis.id, result="not_effective", user_id=master.id))
    db_session.commit()

    response = master_client.get(LIST_URL)

    assert response.status_code == 200
    [row] = response.json()
    assert row["username"] == "other"
    assert row["feedback"]["result"] == "not_effective"
    assert row["feedback"]["username"] == "boss"
    assert row["feedback"]["createdAt"].endswith("Z")


# 메시지가 연결된 직원 진단을 마스터가 조회하면 isMine false, messageId null인지 확인
def test_list_hides_message_id_of_others(master_client, db_session, other, fake_patterns):
    add_message(db_session, add_diagnosis(db_session, other, recorded=True))

    response = master_client.get(LIST_URL)

    assert response.status_code == 200
    [row] = response.json()
    assert row["isMine"] is False
    assert row["messageId"] is None


# 비활성 직원의 진단을 넣고 마스터에게 userActive false로 보이는지 확인
def test_list_inactive_user_flag(master_client, db_session, create_user, fake_patterns):
    inactive = create_user("gone", "test1234", is_active=False)
    add_diagnosis(db_session, inactive, recorded=True)

    response = master_client.get(LIST_URL)

    assert response.status_code == 200
    [row] = response.json()
    assert row["userActive"] is False


# 패턴표에 없는 pattern_id를 넣으면 diagnosisType이 null인지 확인
def test_list_unknown_pattern_type_is_null(logged_in_client, db_session, tester, fake_patterns):
    diagnosis = add_diagnosis(db_session, tester, recorded=True)
    diagnosis.pattern_id = "T-9999"
    db_session.commit()

    response = logged_in_client.get(LIST_URL)

    assert response.status_code == 200
    [row] = response.json()
    assert row["diagnosisType"] is None


# created_at이 다른 진단 3개를 섞어 넣고 최신 것부터 나오는지 확인
def test_list_sorted_newest_first(logged_in_client, db_session, tester, fake_patterns):
    diagnoses = []
    for day in (2, 3, 1):
        diagnosis = add_diagnosis(db_session, tester, recorded=True)
        diagnosis.created_at = datetime(2026, 1, day, tzinfo=timezone.utc)
        db_session.commit()
        diagnoses.append(diagnosis)
    second, newest, oldest = diagnoses

    response = logged_in_client.get(LIST_URL)

    assert listed_ids(response) == [newest.id, second.id, oldest.id]
