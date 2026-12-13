import secrets
from datetime import timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from aid.db.database import get_db
from aid.db.models import User, UserSession, now_utc

# 로그인 세션을 만들고 지우고, 쿠키로 현재 사용자를 찾아 주는 파일

SESSION_COOKIE_NAME = "aid_session"
SESSION_HOURS = 24


def create_session(db: Session, user_id: int) -> str:
    """사용자의 세션을 저장하고 세션 id를 돌려줌 (만료는 지금부터 24시간, 연장 없음)"""
    session_id = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            id=session_id,
            user_id=user_id,
            expires_at=now_utc() + timedelta(hours=SESSION_HOURS),
        )
    )
    db.commit()
    return session_id


def delete_session(db: Session, session_id: str) -> None:
    """세션이 있으면 지움"""
    session = db.get(UserSession, session_id)
    if session is not None:
        db.delete(session)
        db.commit()


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """쿠키의 세션으로 로그인한 사용자를 찾음. 로그인 상태가 아니면 401"""
    unauthorized = HTTPException(status_code=401, detail="로그인이 필요함")

    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if not session_id:
        raise unauthorized

    session = db.get(UserSession, session_id)
    if session is None:
        raise unauthorized

    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now_utc():
        db.delete(session)
        db.commit()
        raise unauthorized

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user
