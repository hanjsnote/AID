import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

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
