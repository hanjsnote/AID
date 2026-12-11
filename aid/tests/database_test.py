import pytest
from sqlalchemy import text

from aid.db import database

# DB 주소 변환, 환경 변수 확인, 세션 닫기, SQLite 테스트 설정을 확인하는 테스트

# "postgresql://" 주소를 넣으면 "postgresql+psycopg://"로 바뀌고 뒤의 쿼리는 유지되는지 확인
def test_normalize_url_converts_postgres_scheme():
    result = database.normalize_url("postgresql://u:p@host/db?sslmode=require")
    assert result == "postgresql+psycopg://u:p@host/db?sslmode=require"

# "sqlite://" 주소를 넣으면 그대로 돌아오는지 확인
def test_normalize_url_keeps_sqlite():
    assert database.normalize_url("sqlite://") == "sqlite://"

# get_db 사용이 끝나면 세션의 close가 호출되는지 확인
def test_get_db_closes_session(monkeypatch):
    closed = []

    class FakeSession:
        def close(self):
            closed.append(True)

    monkeypatch.setattr(database, "SessionLocal", FakeSession)
    generator = database.get_db()
    next(generator)
    assert closed == []
    generator.close()
    assert closed == [True]

# DATABASE_URL이 없으면 변수 이름이 담긴 에러가 나는지 확인
def test_get_database_url_raises_without_env(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        database.get_database_url()

# 테스트용 SQLite 엔진에서 외래 키 검사가 켜져 있는지 확인
def test_sqlite_foreign_keys_enabled(db_engine):
    with db_engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
