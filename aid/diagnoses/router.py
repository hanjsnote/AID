from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from aid.auth.session import get_current_user
from aid.db.database import get_db
from aid.db.models import Diagnosis, Feedback, ReportAnalysis, User, now_utc
from aid.engine.pattern_engine import get_patterns

# 진단을 실행 목록에 추가하고 빼는 API와, 효과를 선택하고 되돌리는 API,
# 실행 목록을 조회하는 API를 모아 둔 파일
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


class DiagnosisOut(BaseModel):
    """화면에 돌려주는 실행 목록의 진단 1건"""

    id: int
    username: str
    userActive: bool
    isMine: bool
    patternId: str
    diagnosisType: str | None
    createdAt: datetime
    recordedAt: datetime
    feedback: FeedbackOut | None
    messageId: int | None
    source: str
    unitName: str | None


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


@router.get("")
def list_diagnoses(
    feedback: Literal["pending", "done"] | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DiagnosisOut]:
    """실행 목록을 최신 진단부터 돌려줌 (직원은 자기 것만, 마스터는 전체)
    feedback이 pending이면 효과 확인 전, done이면 효과 확인이 끝난 것만 돌려줌"""
    presser = aliased(User)  # 효과를 누른 사람
    statement = (
        select(Diagnosis, User, Feedback, presser)
        .join(User, User.id == Diagnosis.user_id)
        .outerjoin(Feedback, Feedback.diagnosis_id == Diagnosis.id)
        .outerjoin(presser, presser.id == Feedback.user_id)
        .where(Diagnosis.recorded_at.is_not(None))
        .order_by(Diagnosis.created_at.desc(), Diagnosis.id.desc())
    )
    if current_user.role != "master":
        statement = statement.where(Diagnosis.user_id == current_user.id)
    if feedback == "pending":
        statement = statement.where(Feedback.id.is_(None))
    elif feedback == "done":
        statement = statement.where(Feedback.id.is_not(None))

    diagnosis_types = {pattern["pattern_id"]: pattern["diagnosis"] for pattern in get_patterns()}

    rows = db.execute(statement).all()

    # 보고서 진단은 보고서 카드에서 단위 이름을 찾아 옴 (보고서 진단이 있을 때만 1번 조회)
    report_message_ids = {
        row[0].message_id
        for row in rows
        if row[0].source == "report" and row[0].message_id is not None
    }
    unit_names = {}  # 진단 id -> 카드의 단위 이름
    if report_message_ids:
        analyses = db.execute(
            select(ReportAnalysis.message_id, ReportAnalysis.payload).where(
                ReportAnalysis.message_id.in_(report_message_ids)
            )
        )
        for _, payload in analyses:
            for card in payload.get("cards", []):
                if isinstance(card.get("diagnosisId"), int):
                    unit_names[card["diagnosisId"]] = card.get("unitName")

    result = []
    for diagnosis, owner, selected, selected_by in rows:
        is_mine = diagnosis.user_id == current_user.id
        feedback_out = None
        if selected is not None:
            feedback_out = FeedbackOut(
                result=selected.result,
                username=selected_by.username,
                createdAt=as_utc(selected.created_at),
            )
        result.append(
            DiagnosisOut(
                id=diagnosis.id,
                username=owner.username,
                userActive=owner.is_active,
                isMine=is_mine,
                patternId=diagnosis.pattern_id,
                diagnosisType=diagnosis_types.get(diagnosis.pattern_id),
                createdAt=as_utc(diagnosis.created_at),
                recordedAt=as_utc(diagnosis.recorded_at),
                feedback=feedback_out,
                messageId=diagnosis.message_id if is_mine else None,
                source=diagnosis.source,
                unitName=unit_names.get(diagnosis.id),
            )
        )
    return result


@router.post("/{diagnosis_id}/record", status_code=204)
def record_diagnosis(
    diagnosis_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """진단을 실행 목록에 추가함
    (이미 실행 목록에 있는 진단이면 409, 같은 패턴의 다른 진단은 추가할 수 있음)"""
    diagnosis = get_visible_diagnosis(db, diagnosis_id, current_user)

    if diagnosis.recorded_at is not None:
        raise HTTPException(status_code=409, detail="이미 실행 목록에 있는 진단이에요")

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
