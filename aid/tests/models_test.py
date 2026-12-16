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

def make_message(session, user):
    """테스트용 assistant 메시지를 저장해서 돌려줌"""
    message = models.Message(user_id=user.id, role="assistant", content="보고서 분석")
    session.add(message)
    session.commit()
    return message

# 한글과 중첩 목록이 든 payload를 저장하고 세션을 비운 뒤 다시 읽어도 같은 dict, 같은 file_name인지 확인
def test_report_analysis_saves_payload_json(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    message = make_message(db_session, user)
    payload = {"version": 1, "cards": [{"unitName": "전체", "diagnosisId": 1}], "skipped": []}
    row = models.ReportAnalysis(
        user_id=user.id, message_id=message.id, file_name="보고서.xlsx", payload=payload
    )
    db_session.add(row)
    db_session.commit()
    row_id = row.id
    db_session.expire_all()

    saved = db_session.get(models.ReportAnalysis, row_id)
    assert saved.payload == payload
    assert saved.file_name == "보고서.xlsx"

# created_at을 안 넣고 저장하면 자동으로 값이 채워지는지 확인
def test_report_analysis_created_at_default(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    row = models.ReportAnalysis(user_id=user.id, file_name="a.xlsx", payload={"version": 1})
    db_session.add(row)
    db_session.commit()
    db_session.refresh(row)
    assert row.created_at is not None

# 연결된 메시지를 지우면 분석 행은 남고 message_id만 None이 되는지 확인
def test_report_analysis_message_delete_sets_null(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    message = make_message(db_session, user)
    row = models.ReportAnalysis(
        user_id=user.id, message_id=message.id, file_name="a.xlsx", payload={"version": 1}
    )
    db_session.add(row)
    db_session.commit()
    row_id = row.id

    db_session.delete(message)
    db_session.commit()
    db_session.expire_all()

    kept = db_session.get(models.ReportAnalysis, row_id)
    assert kept is not None
    assert kept.message_id is None

# 같은 message_id로 분석 행을 두 개 저장하면 IntegrityError가 나는지 확인
def test_report_analysis_message_id_unique(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    message = make_message(db_session, user)
    db_session.add(models.ReportAnalysis(
        user_id=user.id, message_id=message.id, file_name="a.xlsx", payload={"version": 1}
    ))
    db_session.commit()
    db_session.add(models.ReportAnalysis(
        user_id=user.id, message_id=message.id, file_name="b.xlsx", payload={"version": 1}
    ))
    with pytest.raises(IntegrityError):
        db_session.commit()

# 대화 내역을 지우면 그 사용자의 분석 행이 모두 message_id NULL이 되므로, 유일 제약이 NULL 여러 개를 허용하는지(같은 사용자의 message_id=None 행 2개가 모두 저장되는지) 확인
def test_report_analysis_message_id_nullable(db_engine, db_session):
    Base.metadata.create_all(db_engine)
    user = make_user(db_session)
    for name in ("a.xlsx", "b.xlsx"):
        db_session.add(models.ReportAnalysis(
            user_id=user.id, message_id=None, file_name=name, payload={"version": 1},
        ))
    db_session.commit()
    rows = db_session.scalars(select(models.ReportAnalysis)).all()
    assert len(rows) == 2
    assert all(row.message_id is None for row in rows)
