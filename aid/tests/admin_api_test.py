import pytest
from sqlalchemy import func, select

from aid.auth.password import verify_password
from aid.auth.session import create_session
from aid.db.models import User, UserSession

# 마스터 전용 계정 관리 API(목록 조회, 직원 추가·비활성화·재활성화)를 확인하는 테스트

URL = "/api/admin/users"


def find_user(db_session, username):
    """아이디로 DB의 사용자를 찾음 (없으면 None)"""
    return db_session.scalar(select(User).where(User.username == username))


def count_users(db_session):
    """users 테이블의 행 수를 셈"""
    return db_session.scalar(select(func.count(User.id)))


def count_sessions(db_session, user_id):
    """사용자 한 명의 로그인 세션 수를 셈"""
    return db_session.scalar(
        select(func.count(UserSession.id)).where(UserSession.user_id == user_id)
    )


def active_url(user_id):
    """계정 하나의 비활성화·재활성화 주소를 만듦"""
    return f"{URL}/{user_id}/active"


# 로그인 없이 계정 목록을 부르면 401인지 확인
def test_admin_users_requires_login(api_client):
    response = api_client.get(URL)

    assert response.status_code == 401


# 직원이 계정 목록을 부르면 403인지 확인
def test_admin_users_staff_forbidden(logged_in_client):
    response = logged_in_client.get(URL)

    assert response.status_code == 403
    assert response.json()["detail"] == "마스터만 쓸 수 있어요"


# 직원이 계정을 추가하면 403이고 users 행이 늘지 않는지 확인
def test_admin_create_user_staff_forbidden(logged_in_client, db_session):
    response = logged_in_client.post(URL, json={"username": "kim", "password": "12345678"})

    assert response.status_code == 403
    assert find_user(db_session, "kim") is None


# 목록이 마스터 → 활성 직원 → 비활성 직원, 묶음 안 id 순인지 확인
def test_admin_users_list_order(master_client, create_user):
    create_user("old", "test1234", is_active=False)
    create_user("staff1", "test1234")
    create_user("staff2", "test1234")
    create_user("chief", "test1234", role="master")

    response = master_client.get(URL)

    assert response.status_code == 200
    usernames = [row["username"] for row in response.json()]
    assert usernames == ["boss", "chief", "staff1", "staff2", "old"]


# 목록 행의 키와 createdAt 형식 확인
def test_admin_users_list_keys(master_client):
    response = master_client.get(URL)

    row = response.json()[0]
    assert set(row) == {"id", "username", "role", "isActive", "createdAt"}
    assert row["createdAt"].endswith("Z")


# 마스터가 직원을 추가하면 201과 staff 행이 생기고 비밀번호는 해시로 저장되는지 확인
def test_admin_create_user(master_client, db_session):
    response = master_client.post(URL, json={"username": "kim", "password": "password12"})

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "username", "role", "isActive", "createdAt"}
    assert body["role"] == "staff"
    assert body["isActive"] is True

    user = find_user(db_session, "kim")
    assert user.role == "staff"
    assert user.password_hash != "password12"
    assert verify_password(user.password_hash, "password12")


# 추가한 직원 계정으로 로그인되는지 확인
def test_admin_created_user_can_login(master_client):
    created = master_client.post(URL, json={"username": "kim", "password": "password12"})
    assert created.status_code == 201

    response = master_client.post(
        "/api/auth/login", json={"username": "kim", "password": "password12"}
    )

    assert response.status_code == 204


# 아이디 앞뒤 공백이 제거되어 저장되는지 확인
def test_admin_create_user_strips_spaces(master_client, db_session):
    response = master_client.post(URL, json={"username": " kim ", "password": "password12"})

    assert response.status_code == 201
    assert response.json()["username"] == "kim"
    assert find_user(db_session, "kim") is not None


# 한글 아이디가 허용되는지 확인
def test_admin_create_user_korean_username(master_client):
    response = master_client.post(URL, json={"username": "김철수", "password": "password12"})

    assert response.status_code == 201
    assert response.json()["username"] == "김철수"


# 규칙에 안 맞는 아이디는 422와 문자열 detail인지 확인
@pytest.mark.parametrize("username", ["k", "a" * 21, "Kim", "ki m", "kim!"])
def test_admin_create_user_invalid_username(master_client, db_session, username):
    response = master_client.post(URL, json={"username": username, "password": "password12"})

    assert response.status_code == 422
    assert response.json()["detail"] == "아이디는 한글·영문 소문자·숫자 2~20자로 입력하세요"
    assert count_users(db_session) == 1  # 마스터 boss만 있음


# 8자 미만 비밀번호는 422와 문자열 detail인지 확인
def test_admin_create_user_short_password(master_client, db_session):
    response = master_client.post(URL, json={"username": "kim", "password": "1234567"})

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert find_user(db_session, "kim") is None


# 마스터·비활성 계정 아이디와 겹쳐도 409인지 확인
def test_admin_create_user_duplicate(master_client, create_user):
    create_user("old", "test1234", is_active=False)

    for username in ["boss", "old"]:
        response = master_client.post(URL, json={"username": username, "password": "password12"})

        assert response.status_code == 409
        assert response.json()["detail"] == "이미 있는 아이디예요"


# 직원이 비활성화를 부르면 403이고 대상은 그대로 활성인지 확인
def test_admin_deactivate_staff_forbidden(logged_in_client, create_user, db_session):
    target = create_user("kim", "test1234")

    response = logged_in_client.delete(active_url(target.id))

    assert response.status_code == 403
    assert response.json()["detail"] == "마스터만 쓸 수 있어요"
    assert find_user(db_session, "kim").is_active is True


# 직원이 재활성화를 부르면 403이고 대상은 그대로 비활성인지 확인
def test_admin_activate_staff_forbidden(logged_in_client, create_user, db_session):
    target = create_user("kim", "test1234", is_active=False)

    response = logged_in_client.post(active_url(target.id))

    assert response.status_code == 403
    assert find_user(db_session, "kim").is_active is False


# 없는 계정을 비활성화하면 404인지 확인
def test_admin_deactivate_not_found(master_client):
    response = master_client.delete(active_url(99999))

    assert response.status_code == 404
    assert response.json()["detail"] == "계정을 찾을 수 없어요"


# 없는 계정을 재활성화하면 404인지 확인
def test_admin_activate_not_found(master_client):
    response = master_client.post(active_url(99999))

    assert response.status_code == 404


# 다른 마스터 계정은 비활성화할 수 없는지 확인
def test_admin_deactivate_master_forbidden(master_client, create_user, db_session):
    target = create_user("chief", "test1234", role="master")

    response = master_client.delete(active_url(target.id))

    assert response.status_code == 403
    assert response.json()["detail"] == "마스터 계정은 바꿀 수 없어요"
    assert find_user(db_session, "chief").is_active is True


# 마스터 본인 계정도 비활성화할 수 없고 계속 로그인 상태인지 확인
def test_admin_deactivate_self_forbidden(master_client, db_session):
    boss_id = find_user(db_session, "boss").id

    response = master_client.delete(active_url(boss_id))

    assert response.status_code == 403
    assert master_client.get(URL).status_code == 200


# 마스터 계정에 재활성화를 부르면 403인지 확인
def test_admin_activate_master_forbidden(master_client, create_user):
    target = create_user("chief", "test1234", role="master")

    response = master_client.post(active_url(target.id))

    assert response.status_code == 403
    assert response.json()["detail"] == "마스터 계정은 바꿀 수 없어요"


# 마스터가 직원을 비활성화하면 204이고 DB가 비활성으로 바뀌는지 확인
def test_admin_deactivate_staff(master_client, create_user, db_session):
    target = create_user("kim", "test1234")

    response = master_client.delete(active_url(target.id))

    assert response.status_code == 204
    assert find_user(db_session, "kim").is_active is False


# 비활성화하면 그 직원의 모든 기기 세션만 지워지는지 확인
def test_admin_deactivate_deletes_sessions(master_client, create_user, db_session):
    target = create_user("kim", "test1234")
    other = create_user("lee", "test1234")
    create_session(db_session, target.id)
    create_session(db_session, target.id)
    create_session(db_session, other.id)

    response = master_client.delete(active_url(target.id))

    assert response.status_code == 204
    assert count_sessions(db_session, target.id) == 0
    assert count_sessions(db_session, other.id) == 1
    assert master_client.get(URL).status_code == 200


# 비활성화된 직원은 로그인할 수 없는지 확인
def test_admin_deactivated_user_cannot_login(master_client, create_user):
    target = create_user("kim", "test1234")
    assert master_client.delete(active_url(target.id)).status_code == 204

    response = master_client.post(
        "/api/auth/login", json={"username": "kim", "password": "test1234"}
    )

    assert response.status_code == 401


# 이미 비활성인 직원을 다시 비활성화하면 409인지 확인
def test_admin_deactivate_already_inactive(master_client, create_user):
    target = create_user("kim", "test1234", is_active=False)

    response = master_client.delete(active_url(target.id))

    assert response.status_code == 409
    assert response.json()["detail"] == "이미 비활성화된 직원이에요"


# 비활성 직원을 재활성화하면 204이고 DB가 활성으로 바뀌는지 확인
def test_admin_activate_staff(master_client, create_user, db_session):
    target = create_user("kim", "test1234", is_active=False)

    response = master_client.post(active_url(target.id))

    assert response.status_code == 204
    assert find_user(db_session, "kim").is_active is True


# 재활성화한 직원이 예전 비밀번호로 로그인되는지 확인
def test_admin_activated_user_can_login(master_client, create_user):
    target = create_user("kim", "oldpass12", is_active=False)
    assert master_client.post(active_url(target.id)).status_code == 204

    response = master_client.post(
        "/api/auth/login", json={"username": "kim", "password": "oldpass12"}
    )

    assert response.status_code == 204


# 이미 활성인 직원을 재활성화하면 409인지 확인
def test_admin_activate_already_active(master_client, create_user):
    target = create_user("kim", "test1234")

    response = master_client.post(active_url(target.id))

    assert response.status_code == 409
    assert response.json()["detail"] == "이미 활성화된 직원이에요"


# 비활성화한 직원이 목록에서 isActive false로 활성 직원 뒤에 나오는지 확인
def test_admin_users_list_after_deactivate(master_client, create_user):
    a = create_user("a", "test1234")
    create_user("b", "test1234")
    assert master_client.delete(active_url(a.id)).status_code == 204

    response = master_client.get(URL)

    rows = response.json()
    assert [row["username"] for row in rows] == ["boss", "b", "a"]
    assert rows[2]["isActive"] is False
