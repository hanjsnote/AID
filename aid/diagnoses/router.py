from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aid.auth.session import get_current_user
from aid.db.database import get_db
from aid.db.models import Diagnosis, Feedback, User, now_utc

# 진단을 실행 목록에 추가하고 빼는 API와, 효과를 선택하고 되돌리는 API를 모아 둔 파일
# (recorded_at이 비어 있으면 실행 목록에 없는 진단이다)

router = APIRouter(prefix="/api/diagnoses")

ALREADY_SELECTED = "이미 효과를 선택한 진단이에요"


class FeedbackCreate(BaseModel):
    """효과를 선택할 때의 데이터"""

    result: Literal["effective", "not_effective"]


class FeedbackOut(BaseModel):
    """화면에 돌려주는 선택 결과"""

    result: str
    username: str
    createdAt: datetime


def as_utc(value: datetime) -> datetime:
    """시각에 timezone이 없으면 UTC를 붙임"""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def get_visible_diagnosis(db: Session, diagnosis_id: int, user: User) -> Diagnosis:
    """내가 볼 수 있는 진단을 찾음. 없거나 볼 수 없으면 404
    (내 진단은 전부, 마스터는 남의 진단 중 실행 목록에 있는 것도 볼 수 있음)"""
    diagnosis = db.get(Diagnosis, diagnosis_id)
    if diagnosis is not None:
        if diagnosis.user_id == user.id:
            return diagnosis
        if user.role == "master" and diagnosis.recorded_at is not None:
            return diagnosis
    raise HTTPException(status_code=404, detail="진단을 찾을 수 없어요")


def get_feedback(db: Session, diagnosis_id: int) -> Feedback | None:
    """진단에 달린 피드백을 찾음 (없으면 None)"""
    return db.scalar(select(Feedback).where(Feedback.diagnosis_id == diagnosis_id))


def has_pending_same_pattern(db: Session, diagnosis: Diagnosis) -> bool:
    """진단 주인의 실행 목록에, 효과 확인 전인 같은 패턴의 다른 진단이 있는지 확인"""
    pending_id = db.scalar(
        select(Diagnosis.id)
        .outerjoin(Feedback, Feedback.diagnosis_id == Diagnosis.id)
        .where(
            Diagnosis.user_id == diagnosis.user_id,
            Diagnosis.pattern_id == diagnosis.pattern_id,
            Diagnosis.id != diagnosis.id,
            Diagnosis.recorded_at.is_not(None),
            Feedback.id.is_(None),
        )
        .limit(1)
    )
    return pending_id is not None


@router.post("/{diagnosis_id}/record", status_code=204)
def record_diagnosis(
    diagnosis_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """진단을 실행 목록에 추가함"""
    diagnosis = get_visible_diagnosis(db, diagnosis_id, current_user)

    if diagnosis.recorded_at is not None:
        raise HTTPException(status_code=409, detail="이미 실행 목록에 있는 진단이에요")
    if has_pending_same_pattern(db, diagnosis):
        raise HTTPException(
            status_code=409, detail="효과 확인 전인 같은 진단이 이미 실행 목록에 있어요"
        )

    diagnosis.recorded_at = now_utc()
    db.commit()
    return Response(status_code=204)


@router.delete("/{diagnosis_id}/record", status_code=204)
def cancel_record(
    diagnosis_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """진단을 실행 목록에서 뺌 (효과 확인이 끝난 진단은 마스터만 뺄 수 있고, 피드백도 지워짐)"""
    diagnosis = get_visible_diagnosis(db, diagnosis_id, current_user)

    if diagnosis.recorded_at is None:
        raise HTTPException(status_code=409, detail="실행 목록에 없는 진단이에요")

    feedback = get_feedback(db, diagnosis.id)
    if feedback is not None:
        if current_user.role != "master":
            raise HTTPException(status_code=409, detail="이미 효과 확인이 끝난 진단이에요")
        db.delete(feedback)

    diagnosis.recorded_at = None
    db.commit()
    return Response(status_code=204)


@router.post("/{diagnosis_id}/feedback", status_code=201)
def create_feedback(
    diagnosis_id: int,
    body: FeedbackCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FeedbackOut:
    """실행 목록에 있는 진단의 효과를 선택함 (진단당 1번)"""
    diagnosis = get_visible_diagnosis(db, diagnosis_id, current_user)

    if diagnosis.recorded_at is None:
        raise HTTPException(status_code=409, detail="실행 목록에 없는 진단이에요")
    if get_feedback(db, diagnosis.id) is not None:
        raise HTTPException(status_code=409, detail=ALREADY_SELECTED)

    feedback = Feedback(diagnosis_id=diagnosis.id, result=body.result, user_id=current_user.id)
    db.add(feedback)
    try:
        db.commit()
    except IntegrityError:
        # 거의 동시에 두 번 눌려 먼저 저장된 선택이 있는 경우
        db.rollback()
        raise HTTPException(status_code=409, detail=ALREADY_SELECTED)

    return FeedbackOut(
        result=feedback.result,
        username=current_user.username,
        createdAt=as_utc(feedback.created_at),
    )


@router.delete("/{diagnosis_id}/feedback", status_code=204)
def undo_feedback(
    diagnosis_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """선택한 효과를 되돌림 (마스터만 가능, 진단은 실행 목록에 남음)"""
    if current_user.role != "master":
        raise HTTPException(status_code=403, detail="마스터만 되돌릴 수 있어요")

    diagnosis = get_visible_diagnosis(db, diagnosis_id, current_user)
    feedback = get_feedback(db, diagnosis.id)
    if feedback is None:
        raise HTTPException(status_code=409, detail="선택된 효과가 없는 진단이에요")

    db.delete(feedback)
    db.commit()
    return Response(status_code=204)
