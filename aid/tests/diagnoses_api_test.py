import pytest

from sqlalchemy import select

from aid.db.models import Diagnosis, Feedback, User, now_utc

# 진단을 실행 목록에 추가하고 빼는 API(/api/diagnoses/{id}/record)를 확인하는 테스트

PATTERN_ID = "T-0001"


def record_url(diagnosis_id):
    """진단 1건의 실행 목록 API 주소를 만듦"""
    return f"/api/diagnoses/{diagnosis_id}/record"


def get_user(db_session, username):
    """아이디로 사용자를 찾음"""
    return db_session.scalar(select(User).where(User.username == username))


def add_diagnosis(db_session, user, recorded=False):
    """사용자의 진단을 저장하고 돌려줌 (recorded=True면 실행 목록에 있는 상태)"""
    diagnosis = Diagnosis(
        user_id=user.id,
        pattern_id=PATTERN_ID,
        directions={},
        source="chat",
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


# 효과 확인 전인 같은 패턴이 실행 목록에 있으면 409인지 확인
def test_record_same_pattern_pending_returns_409(logged_in_client, db_session, tester):
    add_diagnosis(db_session, tester, recorded=True)
    diagnosis = add_diagnosis(db_session, tester)

    response = logged_in_client.post(record_url(diagnosis.id))

    assert response.status_code == 409
    assert response.json()["detail"] == "효과 확인 전인 같은 진단이 이미 실행 목록에 있어요"
    assert reload(db_session, diagnosis).recorded_at is None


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
