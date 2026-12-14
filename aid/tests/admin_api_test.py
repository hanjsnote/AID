import pytest
from sqlalchemy import func, select

from aid.auth.password import verify_password
from aid.db.models import User

# 마스터 전용 계정 관리 API(목록 조회, 직원 추가)를 확인하는 테스트

URL = "/api/admin/users"


def find_user(db_session, username):
    """아이디로 DB의 사용자를 찾음 (없으면 None)"""
    return db_session.scalar(select(User).where(User.username == username))


def count_users(db_session):
    """users 테이블의 행 수를 셈"""
    return db_session.scalar(select(func.count(User.id)))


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
