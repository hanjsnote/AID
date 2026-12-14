import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from aid.db import models
from aid.db.database import Base

# 테이블 5개 생성, 유일 제약, 기본값, ON DELETE SET NULL 동작을 확인하는 테스트

def make_user(session, username="kim"):
    """테스트용 사용자를 저장해서 돌려줌"""
    user = models.User(username=username, password_hash="hash", role="staff")
    session.add(user)
    session.commit()
    return user

def make_diagnosis(session, user, message_id=None):
    """테스트용 진단을 저장해서 돌려줌"""
    diagnosis = models.Diagnosis(
        user_id=user.id, message_id=message_id, pattern_id="P001",
        directions={"ctr": "down"}, source="chat",
    )
    session.add(diagnosis)
    session.commit()
    return diagnosis

# create_all을 실행한 뒤 users, sessions, messages, diagnoses, feedbacks 테이블 5개가 있는지 확인
def test_create_all_makes_five_tables(db_engine):
    Base.metadata.create_all(db_engine)
    tables = set(inspect(db_engine).get_table_names())
    assert {"users", "sessions", "messages", "diagnoses", "feedbacks"} <= tables

# 같은 username의 사용자를 두 번 저장하면 IntegrityError가 나는지 확인
def test_username_must_be_unique(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    make_user(db_session, "kim")
    db_session.add(models.User(username="kim", password_hash="h2", role="staff"))
    with pytest.raises(IntegrityError):
        db_session.commit()

# is_active를 안 넣고 저장한 새 사용자의 is_active가 True인지 확인
def test_user_is_active_default_true(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    assert user.is_active is True

# recorded_at 없이 진단을 저장했을 때 recorded_at이 None인지 확인
def test_diagnosis_recorded_at_defaults_to_none(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    diagnosis = make_diagnosis(db_session, user)
    db_session.refresh(diagnosis)
    assert diagnosis.recorded_at is None

# 같은 진단에 피드백을 두 번 저장하면 IntegrityError가 나는지 확인
def test_feedback_one_per_diagnosis(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    diagnosis = make_diagnosis(db_session, user)
    db_session.add(models.Feedback(diagnosis_id=diagnosis.id, result="effective", user_id=user.id))
    db_session.commit()
    db_session.add(models.Feedback(diagnosis_id=diagnosis.id, result="not_effective", user_id=user.id))
    with pytest.raises(IntegrityError):
        db_session.commit()

# 진단이 연결된 메시지를 지우면 진단은 남고 message_id가 None이 되는지 확인
def test_deleting_message_keeps_diagnosis(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    message = models.Message(user_id=user.id, role="assistant", content="안녕")
    db_session.add(message)
    db_session.commit()
    diagnosis = make_diagnosis(db_session, user, message_id=message.id)
    diagnosis_id = diagnosis.id

    db_session.delete(message)
    db_session.commit()
    db_session.expire_all()

    kept = db_session.scalars(select(models.Diagnosis).where(models.Diagnosis.id == diagnosis_id)).one()
    assert kept.message_id is None
