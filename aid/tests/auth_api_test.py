from sqlalchemy import select

from aid.auth.password import verify_password
from aid.auth.session import SESSION_COOKIE_NAME, create_session
from aid.db.models import User, UserSession, now_utc
from datetime import timedelta

# 로그인·로그아웃·내 정보·비밀번호 변경 API(/api/auth/login, /logout, /me, /password)를 확인하는 테스트 파일

URL = "/api/auth"
GOOD = {"username": "boss", "password": "test1234"}
BAD = {"username": "boss", "password": "wrong123"}
CHANGE = {"currentPassword": "test1234", "newPassword": "newpass123"}
WRONG_CURRENT = "현재 비밀번호가 맞지 않아요"


def count_sessions(db_session) -> int:
    """sessions 테이블에 저장된 세션 개수"""
    return len(db_session.scalars(select(UserSession)).all())


def find_user(db_session, username) -> User:
    """아이디로 사용자를 찾음"""
    return db_session.scalars(select(User).where(User.username == username)).one()


def session_ids(db_session, user_id) -> list[str]:
    """그 사용자에게 저장된 세션 id 목록"""
    return list(db_session.scalars(select(UserSession.id).where(UserSession.user_id == user_id)))


# boss/test1234로 로그인하면 204와 보안 쿠키가 오고 세션이 1개 저장되는지 확인
def test_login_success_sets_cookie(api_client, create_user, db_session):
    create_user("boss", "test1234", role="master")

    response = api_client.post(f"{URL}/login", json=GOOD)

    cookie = response.headers["set-cookie"].lower()
    assert response.status_code == 204
    assert "aid_session=" in cookie
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=lax" in cookie
    assert count_sessions(db_session) == 1


# 비밀번호가 틀리면 401과 남은 횟수 9가 오고 세션은 만들어지지 않는지 확인
def test_login_wrong_password(api_client, create_user, db_session):
    create_user("boss", "test1234")

    response = api_client.post(f"{URL}/login", json=BAD)

    assert response.status_code == 401
    assert response.json()["detail"] == {"remaining": 9}
    assert count_sessions(db_session) == 0


# 없는 아이디도 비밀번호가 틀렸을 때와 같은 401 응답인지 확인
def test_login_unknown_user(api_client):
    response = api_client.post(f"{URL}/login", json={"username": "nobody", "password": "test1234"})

    assert response.status_code == 401
    assert response.json()["detail"] == {"remaining": 9}


# 비활성 사용자는 맞는 비밀번호여도 401인지 확인
def test_login_inactive_user(api_client, create_user):
    create_user("boss", "test1234", is_active=False)

    response = api_client.post(f"{URL}/login", json=GOOD)

    assert response.status_code == 401


# 틀린 비밀번호 10번이면 10번째가 429이고, 그 뒤 맞는 비밀번호도 429인지 확인
def test_login_locks_after_10_failures(api_client, create_user):
    create_user("boss", "test1234")

    for _ in range(9):
        assert api_client.post(f"{URL}/login", json=BAD).status_code == 401
    tenth = api_client.post(f"{URL}/login", json=BAD)
    after = api_client.post(f"{URL}/login", json=GOOD)

    assert tenth.status_code == 429
    assert "retryAfter" in tenth.json()["detail"]
    assert after.status_code == 429


# 3번 틀리고 성공한 뒤 1번 틀리면 남은 횟수가 다시 9인지 확인
def test_login_success_resets_failures(api_client, create_user):
    create_user("boss", "test1234")

    for _ in range(3):
        api_client.post(f"{URL}/login", json=BAD)
    assert api_client.post(f"{URL}/login", json=GOOD).status_code == 204
    response = api_client.post(f"{URL}/login", json=BAD)

    assert response.status_code == 401
    assert response.json()["detail"] == {"remaining": 9}


# master 사용자로 로그인한 뒤 /me가 이름과 권한을 돌려주는지 확인
def test_me_returns_user(api_client, create_user):
    create_user("boss", "test1234", role="master")
    api_client.post(f"{URL}/login", json=GOOD)

    response = api_client.get(f"{URL}/me")

    assert response.status_code == 200
    assert response.json() == {"username": "boss", "role": "master"}


# 쿠키 없이 /me를 부르면 401인지 확인
def test_me_without_login(api_client):
    response = api_client.get(f"{URL}/me")

    assert response.status_code == 401


# 세션 만료 시각을 과거로 바꾸면 /me가 401이고 세션 행이 지워지는지 확인
def test_me_expired_session(api_client, create_user, db_session):
    create_user("boss", "test1234")
    api_client.post(f"{URL}/login", json=GOOD)
    session = db_session.scalars(select(UserSession)).one()
    session.expires_at = now_utc() - timedelta(minutes=1)
    db_session.commit()

    response = api_client.get(f"{URL}/me")

    assert response.status_code == 401
    assert count_sessions(db_session) == 0


# 로그인 뒤 사용자를 비활성화하면 /me가 401인지 확인
def test_me_inactive_after_login(api_client, create_user, db_session):
    create_user("boss", "test1234")
    api_client.post(f"{URL}/login", json=GOOD)
    user = db_session.scalars(select(User)).one()
    user.is_active = False
    db_session.commit()

    response = api_client.get(f"{URL}/me")

    assert response.status_code == 401


# 로그인 → 로그아웃하면 204, 세션이 지워지고 /me가 401인지 확인
def test_logout_deletes_session(api_client, create_user, db_session):
    create_user("boss", "test1234")
    api_client.post(f"{URL}/login", json=GOOD)

    logout = api_client.post(f"{URL}/logout")
    me = api_client.get(f"{URL}/me")

    assert logout.status_code == 204
    assert count_sessions(db_session) == 0
    assert me.status_code == 401


# 로그인하지 않고 로그아웃해도 204인지 확인
def test_logout_without_login(api_client):
    response = api_client.post(f"{URL}/logout")

    assert response.status_code == 204


# 로그인 없이 비밀번호를 바꾸면 401인지 확인
def test_change_password_requires_login(api_client):
    response = api_client.put(f"{URL}/password", json=CHANGE)

    assert response.status_code == 401


# 현재 비밀번호가 맞으면 204이고 새 비밀번호의 해시로 바뀌는지 확인
def test_change_password_success(logged_in_client, db_session):
    response = logged_in_client.put(f"{URL}/password", json=CHANGE)
    db_session.rollback()  # API가 commit하지 않았다면 여기서 되돌려짐
    password_hash = find_user(db_session, "tester").password_hash

    assert response.status_code == 204
    assert verify_password(password_hash, "newpass123")
    assert not verify_password(password_hash, "test1234")


# 바꾼 뒤에도 지금 기기는 로그인 상태인지 확인
def test_change_password_keeps_current_session(logged_in_client):
    assert logged_in_client.put(f"{URL}/password", json=CHANGE).status_code == 204

    response = logged_in_client.get(f"{URL}/me")

    assert response.status_code == 200


# 바꾸면 내 다른 기기 세션만 지워지고 다른 사용자 세션은 남는지 확인
def test_change_password_deletes_other_sessions(logged_in_client, create_user, db_session):
    tester_id = find_user(db_session, "tester").id
    create_session(db_session, tester_id)
    create_session(db_session, tester_id)
    other_id = create_user("other", "test1234").id
    other_session = create_session(db_session, other_id)

    response = logged_in_client.put(f"{URL}/password", json=CHANGE)
    db_session.rollback()  # API가 commit하지 않았다면 여기서 되돌려짐

    assert response.status_code == 204
    assert session_ids(db_session, tester_id) == [logged_in_client.cookies[SESSION_COOKIE_NAME]]
    assert session_ids(db_session, other_id) == [other_session]


# 바꾼 비밀번호로 다시 로그인되는지 확인
def test_change_password_login_with_new(logged_in_client):
    assert logged_in_client.put(f"{URL}/password", json=CHANGE).status_code == 204
    logged_in_client.post(f"{URL}/logout")

    response = logged_in_client.post(
        f"{URL}/login", json={"username": "tester", "password": "newpass123"}
    )

    assert response.status_code == 204


# 예전 비밀번호로는 로그인이 안 되는지 확인
def test_change_password_old_password_fails(logged_in_client):
    assert logged_in_client.put(f"{URL}/password", json=CHANGE).status_code == 204
    logged_in_client.post(f"{URL}/logout")

    response = logged_in_client.post(
        f"{URL}/login", json={"username": "tester", "password": "test1234"}
    )

    assert response.status_code == 401


# 현재 비밀번호가 틀리면 422이고 해시와 세션이 그대로인지 확인
def test_change_password_wrong_current(logged_in_client, db_session):
    before = find_user(db_session, "tester").password_hash

    response = logged_in_client.put(
        f"{URL}/password", json={"currentPassword": "wrongpass1", "newPassword": "newpass123"}
    )

    assert response.status_code == 422
    assert response.json()["detail"] == WRONG_CURRENT
    assert find_user(db_session, "tester").password_hash == before
    assert logged_in_client.get(f"{URL}/me").status_code == 200


# 새 비밀번호가 8자 미만이면 422와 문자열 detail인지 확인
def test_change_password_short_new(logged_in_client, db_session):
    before = find_user(db_session, "tester").password_hash

    response = logged_in_client.put(
        f"{URL}/password", json={"currentPassword": "test1234", "newPassword": "1234567"}
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "비밀번호는 8자 이상이어야 합니다."
    assert find_user(db_session, "tester").password_hash == before


# 현재 비밀번호가 틀리고 새 비밀번호도 짧으면 현재 비밀번호 문구가 먼저 나오는지 확인
def test_change_password_wrong_current_checked_first(logged_in_client):
    response = logged_in_client.put(
        f"{URL}/password", json={"currentPassword": "wrongpass1", "newPassword": "1234567"}
    )

    assert response.status_code == 422
    assert response.json()["detail"] == WRONG_CURRENT


# 마스터도 자기 비밀번호를 바꿀 수 있는지 확인
def test_change_password_master(master_client, db_session):
    response = master_client.put(f"{URL}/password", json=CHANGE)

    assert response.status_code == 204
    assert verify_password(find_user(db_session, "boss").password_hash, "newpass123")
