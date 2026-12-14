import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import case, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aid.auth.password import hash_password, validate_password
from aid.auth.session import get_current_user
from aid.db.database import get_db
from aid.db.models import User, UserSession

# 마스터만 쓰는 계정 관리 API 파일 (전체 계정 목록 조회, 직원 계정 추가·비활성화·재활성화)

router = APIRouter(prefix="/api/admin/users")

USERNAME_PATTERN = re.compile(r"[가-힣a-z0-9]{2,20}")
INVALID_USERNAME = "아이디는 한글·영문 소문자·숫자 2~20자로 입력하세요"
DUPLICATE_USERNAME = "이미 있는 아이디예요"


class UserCreate(BaseModel):
    """직원 계정을 추가할 때 보내는 아이디와 비밀번호 (형식 검사는 엔드포인트에서 함)"""

    username: str
    password: str


class UserOut(BaseModel):
    """화면에 돌려주는 계정 1건"""

    id: int
    username: str
    role: str
    isActive: bool
    createdAt: datetime


def require_master(current_user: User = Depends(get_current_user)) -> User:
    """로그인한 사용자가 마스터인지 확인함. 아니면 403"""
    if current_user.role != "master":
        raise HTTPException(status_code=403, detail="마스터만 쓸 수 있어요")
    return current_user


def as_utc(value: datetime) -> datetime:
    """시각에 timezone이 없으면 UTC를 붙임"""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def to_user_out(user: User) -> UserOut:
    """DB의 사용자를 화면에 돌려주는 모양으로 바꿈 (비밀번호 해시는 넣지 않음)"""
    return UserOut(
        id=user.id,
        username=user.username,
        role=user.role,
        isActive=user.is_active,
        createdAt=as_utc(user.created_at),
    )


@router.get("")
def list_users(
    current_user: User = Depends(require_master),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    """전체 계정을 마스터, 활성 직원, 비활성 직원 순서로 돌려줌 (같은 묶음 안에서는 id 순)"""
    group = case((User.role == "master", 0), (User.is_active.is_(True), 1), else_=2)
    users = db.scalars(select(User).order_by(group, User.id))
    return [to_user_out(user) for user in users]


@router.post("", status_code=201)
def create_staff(
    body: UserCreate,
    current_user: User = Depends(require_master),
    db: Session = Depends(get_db),
) -> UserOut:
    """직원 계정을 추가함
    (아이디·비밀번호 형식이 틀리면 422, 이미 있는 아이디면 409)"""
    username = body.username.strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise HTTPException(status_code=422, detail=INVALID_USERNAME)
    try:
        validate_password(body.password)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    if db.scalar(select(User).where(User.username == username)) is not None:
        raise HTTPException(status_code=409, detail=DUPLICATE_USERNAME)

    user = User(
        username=username,
        password_hash=hash_password(body.password),
        role="staff",
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # 거의 동시에 같은 아이디가 먼저 저장된 경우
        db.rollback()
        raise HTTPException(status_code=409, detail=DUPLICATE_USERNAME)

    return to_user_out(user)


def find_staff(db: Session, user_id: int) -> User:
    """상태를 바꿀 직원 계정을 찾음 (없는 계정이면 404, 마스터 계정이면 403)"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없어요")
    if user.role == "master":
        raise HTTPException(status_code=403, detail="마스터 계정은 바꿀 수 없어요")
    return user


@router.delete("/{user_id}/active", status_code=204)
def deactivate_staff(
    user_id: int,
    current_user: User = Depends(require_master),
    db: Session = Depends(get_db),
) -> Response:
    """직원 계정을 비활성화하고 모든 기기에서 로그아웃시킴 (이미 비활성이면 409)"""
    user = find_staff(db, user_id)
    if not user.is_active:
        raise HTTPException(status_code=409, detail="이미 비활성화된 직원이에요")

    user.is_active = False
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()
    return Response(status_code=204)


@router.post("/{user_id}/active", status_code=204)
def activate_staff(
    user_id: int,
    current_user: User = Depends(require_master),
    db: Session = Depends(get_db),
) -> Response:
    """비활성 직원 계정을 다시 활성화함. 비밀번호는 그대로임 (이미 활성이면 409)"""
    user = find_staff(db, user_id)
    if user.is_active:
        raise HTTPException(status_code=409, detail="이미 활성화된 직원이에요")

    user.is_active = True
    db.commit()
    return Response(status_code=204)
