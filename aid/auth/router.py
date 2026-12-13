from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from aid.auth.password import verify_password
from aid.auth.rate_limit import clear_failures, get_client_ip, raise_if_locked, record_failure
from aid.auth.session import (
    SESSION_COOKIE_NAME,
    SESSION_HOURS,
    create_session,
    delete_session,
    get_current_user,
)
from aid.db.database import get_db
from aid.db.models import User

# 로그인, 로그아웃, 내 정보 확인 API를 모아 둔 파일

router = APIRouter(prefix="/api/auth")

COOKIE_OPTIONS = {"path": "/", "httponly": True, "secure": True, "samesite": "lax"}


class LoginRequest(BaseModel):
    """로그인할 때 보내는 아이디와 비밀번호"""

    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


@router.post("/login", status_code=204)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)) -> Response:
    """아이디·비밀번호를 확인하고 맞으면 세션 쿠키를 줌 (실패 이유는 구분하지 않음)"""
    ip = get_client_ip(request)
    raise_if_locked(ip)

    user = db.scalar(select(User).where(User.username == body.username))
    if user is None or not user.is_active or not verify_password(user.password_hash, body.password):
        record_failure(ip)

    clear_failures(ip)
    session_id = create_session(db, user.id)

    response = Response(status_code=204)
    response.set_cookie(
        SESSION_COOKIE_NAME, session_id, max_age=SESSION_HOURS * 3600, **COOKIE_OPTIONS
    )
    return response


@router.post("/logout", status_code=204)
def logout(request: Request, db: Session = Depends(get_db)) -> Response:
    """세션을 지우고 쿠키를 제거함 (로그인 안 했어도 204)"""
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if session_id:
        delete_session(db, session_id)

    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE_NAME, **COOKIE_OPTIONS)
    return response


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> dict[str, str]:
    """로그인한 사용자의 이름과 권한을 돌려줌"""
    return {"username": user.username, "role": user.role}
