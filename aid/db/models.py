from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from aid.db.database import Base

# 사용자, 로그인 세션, 대화 메시지, 진단 기록, 피드백, 보고서 분석 테이블 6개를 정의하는 파일
# (DB에는 패턴 ID만 저장하고, 패턴표 문구는 저장하지 않는다)

def now_utc() -> datetime:
    """현재 시각을 UTC(timezone 포함)로 돌려줌"""
    return datetime.now(timezone.utc)

class User(Base):
    """로그인 사용자 (직원 삭제는 is_active=False로 비활성화)"""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('master', 'staff')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class UserSession(Base):
    """로그인 세션 (id 자리에 나중에 랜덤 토큰이 들어감)"""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

class Message(Base):
    """대화 메시지 (1인 1대화창이라 user_id로만 구분)"""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_messages_role"),
        Index("ix_messages_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class Diagnosis(Base):
    """진단 기록 (메시지가 지워져도 남도록 message_id는 SET NULL)"""

    __tablename__ = "diagnoses"
    __table_args__ = (
        CheckConstraint("source IN ('chat', 'report')", name="ck_diagnoses_source"),
        Index("ix_diagnoses_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    pattern_id: Mapped[str] = mapped_column(String(100))
    directions: Mapped[dict] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class Feedback(Base):
    """진단에 대한 피드백 (진단 1건당 최대 1개)"""

    __tablename__ = "feedbacks"
    __table_args__ = (
        CheckConstraint("result IN ('effective', 'not_effective')", name="ck_feedbacks_result"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    diagnosis_id: Mapped[int] = mapped_column(
        ForeignKey("diagnoses.id", ondelete="CASCADE"), unique=True
    )
    result: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class ReportAnalysis(Base):
    """보고서 분석 결과 (카드 전체 JSON 저장, 메시지가 지워져도 남도록 message_id는 SET NULL)"""

    __tablename__ = "report_analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    file_name: Mapped[str] = mapped_column(String(255))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
