import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from aid.auth.password import hash_password
from aid.auth.rate_limit import reset_attempts
from aid.db.database import Base, get_db
from aid.db.models import User
from aid.server import app
from aid.usage.limit import reset_usage

# 테스트 전체에서 쓰는 공용 준비물: SQLite 메모리 DB 엔진과 세션

@pytest.fixture
def db_engine():
    """여러 연결이 같은 메모리 DB를 보도록 StaticPool을 쓰고, 외래 키 검사를 켠 엔진"""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    yield engine
    engine.dispose()

@pytest.fixture
def db_session(db_engine):
    """테스트용 DB 세션 (끝나면 닫음)"""
    session = sessionmaker(bind=db_engine)()
    yield session
    session.close()

@pytest.fixture
def create_user(db_session):
    """테스트용 사용자를 만들어 주는 함수를 돌려줌 (비밀번호는 해시로 저장)"""

    def make(username, password, role="staff", is_active=True):
        user = User(
            username=username,
            password_hash=hash_password(password),
            role=role,
            is_active=is_active,
        )
        db_session.add(user)
        db_session.commit()
        return user

    return make

@pytest.fixture
def api_client(db_engine, db_session):
    """테스트 DB를 쓰고 시도 기록을 비운 API 클라이언트 (https 주소라 Secure 쿠키가 전송됨)"""
    Base.metadata.create_all(db_engine)
    app.dependency_overrides[get_db] = lambda: db_session
    reset_attempts()
    reset_usage()
    yield TestClient(app, base_url="https://testserver")
    app.dependency_overrides.clear()
    reset_attempts()
    reset_usage()

@pytest.fixture
def logged_in_client(api_client, create_user):
    """tester 계정을 만들고 로그인까지 마친 API 클라이언트 (세션 쿠키가 담겨 있음)"""
    create_user("tester", "test1234")
    response = api_client.post("/api/auth/login", json={"username": "tester", "password": "test1234"})
    assert response.status_code == 204
    return api_client

@pytest.fixture
def master_client(api_client, create_user):
    """마스터 계정 boss를 만들고 로그인까지 마친 API 클라이언트"""
    create_user("boss", "test1234", role="master")
    response = api_client.post("/api/auth/login", json={"username": "boss", "password": "test1234"})
    assert response.status_code == 204
    return api_client
