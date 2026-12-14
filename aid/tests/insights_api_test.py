from unittest.mock import patch

import pytest

from sqlalchemy import select

from aid.db.models import Diagnosis, Feedback, User, now_utc

# 인사이트 통계 API(GET /api/insights)를 확인하는 테스트

URL = "/api/insights"

# 패턴 ID는 A < B < C 순서다
PATTERN_A = "T-000A"
PATTERN_B = "T-000B"
PATTERN_C = "T-000C"

FAKE_PATTERNS = [
    {"pattern_id": PATTERN_A, "diagnosis": "진단 A"},
    {"pattern_id": PATTERN_B, "diagnosis": "진단 B"},
    {"pattern_id": PATTERN_C, "diagnosis": "진단 C"},
]


@pytest.fixture(autouse=True)
def fake_patterns():
    """실제 패턴표 대신 가짜 패턴표를 쓰게 함"""
    with patch("aid.insights.router.get_patterns", return_value=FAKE_PATTERNS):
        yield


def get_user(db_session, username):
    """아이디로 사용자를 찾음"""
    return db_session.scalar(select(User).where(User.username == username))


def add_diagnosis(db_session, user, pattern_id=PATTERN_A, result=None, recorded=True):
    """사용자의 진단을 저장함 (result를 주면 그 효과를 누른 상태가 됨)"""
    diagnosis = Diagnosis(
        user_id=user.id,
        pattern_id=pattern_id,
        directions={},
        source="chat",
        recorded_at=now_utc() if recorded else None,
    )
    db_session.add(diagnosis)
    db_session.commit()
    if result is not None:
        db_session.add(Feedback(diagnosis_id=diagnosis.id, result=result, user_id=user.id))
        db_session.commit()
    return diagnosis


@pytest.fixture
def tester(logged_in_client, db_session):
    """로그인해 있는 직원 본인"""
    return get_user(db_session, "tester")


@pytest.fixture
def other(create_user):
    """로그인하지 않은 다른 직원"""
    return create_user("other", "test1234")


# 로그인 안 하면 통계를 볼 수 없는지 확인
def test_insights_requires_login(api_client):
    response = api_client.get(URL)

    assert response.status_code == 401


# 효과를 누른 진단이 없으면 빈 배열인지 확인
def test_insights_empty(logged_in_client):
    response = logged_in_client.get(URL)

    assert response.status_code == 200
    assert response.json() == []


# 효과를 안 누른 진단은 통계에서 빠지는지 확인
def test_insights_excludes_without_feedback(logged_in_client, db_session, tester):
    add_diagnosis(db_session, tester, recorded=True)
    add_diagnosis(db_session, tester, recorded=False)

    response = logged_in_client.get(URL)

    assert response.status_code == 200
    assert response.json() == []


# 한 패턴의 효과 확인·있음·없음 수가 맞는지 확인
def test_insights_counts_by_pattern(logged_in_client, db_session, tester):
    add_diagnosis(db_session, tester, result="effective")
    add_diagnosis(db_session, tester, result="effective")
    add_diagnosis(db_session, tester, result="not_effective")
    add_diagnosis(db_session, tester)

    response = logged_in_client.get(URL)

    assert response.json() == [
        {
            "patternId": PATTERN_A,
            "diagnosisType": "진단 A",
            "feedbackCount": 3,
            "effectiveCount": 2,
            "notEffectiveCount": 1,
        }
    ]


# 효과 확인 많은 순, 같으면 패턴 ID 순인지 확인
def test_insights_order_and_tie(logged_in_client, db_session, tester):
    for _ in range(3):
        add_diagnosis(db_session, tester, PATTERN_A, result="effective")
    add_diagnosis(db_session, tester, PATTERN_C, result="effective")
    add_diagnosis(db_session, tester, PATTERN_B, result="effective")

    response = logged_in_client.get(URL)

    assert [row["patternId"] for row in response.json()] == [PATTERN_A, PATTERN_B, PATTERN_C]


# 다른 직원과 비활성 직원의 진단도 집계되는지 확인
def test_insights_includes_other_and_inactive_users(
    logged_in_client, db_session, create_user, tester, other
):
    inactive = create_user("gone", "test1234", is_active=False)
    for user in (tester, other, inactive):
        add_diagnosis(db_session, user, result="effective")

    response = logged_in_client.get(URL)

    assert response.json()[0]["feedbackCount"] == 3


# 패턴표에 없는 ID는 진단 유형이 null이고 숫자는 그대로 나오는지 확인
def test_insights_unknown_pattern_type_null(logged_in_client, db_session, tester):
    add_diagnosis(db_session, tester, "T-9999", result="not_effective")

    response = logged_in_client.get(URL)

    row = response.json()[0]
    assert row["diagnosisType"] is None
    assert row["feedbackCount"] == 1
    assert row["notEffectiveCount"] == 1


# 직원도 회사 통계를 볼 수 있는지 확인
def test_insights_staff_can_view(logged_in_client, db_session, other):
    add_diagnosis(db_session, other, result="effective")

    response = logged_in_client.get(URL)

    assert response.status_code == 200
    assert [row["patternId"] for row in response.json()] == [PATTERN_A]


# 마스터도 같은 통계를 볼 수 있는지 확인
def test_insights_master_can_view(master_client, db_session, other):
    add_diagnosis(db_session, other, result="effective")

    response = master_client.get(URL)

    assert response.status_code == 200
    assert [row["patternId"] for row in response.json()] == [PATTERN_A]


# 응답에 정해진 5개 키만 있는지 확인
def test_insights_response_keys(logged_in_client, db_session, tester):
    add_diagnosis(db_session, tester, result="effective")

    response = logged_in_client.get(URL)

    assert set(response.json()[0]) == {
        "patternId",
        "diagnosisType",
        "feedbackCount",
        "effectiveCount",
        "notEffectiveCount",
    }
