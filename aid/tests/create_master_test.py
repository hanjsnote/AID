import pytest
from sqlalchemy import func, select

from aid.auth.password import verify_password
from aid.db.database import Base
from aid.db.models import User
from aid.scripts.create_master import create_master

# create_master 함수가 마스터 계정을 올바르게 저장하고, 잘못된 입력은 거부하는지 확인하는 테스트


def count_users(session) -> int:
    """저장된 users 행 개수를 돌려줌"""
    return session.scalar(select(func.count()).select_from(User))


# "boss", "test1234"를 넣고 마스터·활성 상태로 저장되며 비밀번호가 해시로 저장되는지 확인
def test_create_master_saves_user(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = create_master(db_session, "boss", "test1234")
    assert user.username == "boss"
    assert user.role == "master"
    assert user.is_active is True
    assert user.password_hash != "test1234"
    assert verify_password(user.password_hash, "test1234") is True


# " boss "를 넣고 앞뒤 공백이 지워진 "boss"로 저장되는지 확인
def test_create_master_strips_username(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = create_master(db_session, " boss ", "test1234")
    assert user.username == "boss"


# 공백뿐인 아이디를 넣고 ValueError가 나며 아무것도 저장되지 않는지 확인
def test_create_master_rejects_blank_username(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    with pytest.raises(ValueError):
        create_master(db_session, "   ", "test1234")
    assert count_users(db_session) == 0


# 7자 비밀번호를 넣고 ValueError가 나며 아무것도 저장되지 않는지 확인
def test_create_master_rejects_short_password(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    with pytest.raises(ValueError):
        create_master(db_session, "boss", "1234567")
    assert count_users(db_session) == 0


# "boss"를 만든 뒤 같은 아이디로 다시 만들면 ValueError가 나고 1개만 남는지 확인
def test_create_master_rejects_duplicate_username(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    create_master(db_session, "boss", "test1234")
    with pytest.raises(ValueError):
        create_master(db_session, "boss", "other123")
    assert count_users(db_session) == 1
