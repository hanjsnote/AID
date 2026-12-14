from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from aid.auth.session import get_current_user
from aid.db.database import get_db
from aid.db.models import Diagnosis, Feedback, User
from aid.engine.pattern_engine import get_patterns

# 효과를 선택한 진단을 패턴별로 세어 돌려주는 인사이트 통계 API 파일

router = APIRouter(prefix="/api/insights")


class InsightOut(BaseModel):
    """화면에 돌려주는 패턴 1개의 통계"""

    patternId: str
    diagnosisType: str | None
    feedbackCount: int
    effectiveCount: int
    notEffectiveCount: int


@router.get("")
def list_insights(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InsightOut]:
    """패턴별 효과 확인 수·효과 있음 수·효과 없음 수를 돌려줌
    (로그인한 사람은 누구나 같은 회사 전체 통계를 보고, 효과 확인이 많은 패턴부터 나온다)"""
    feedback_count = func.count(Feedback.id)
    statement = (
        select(
            Diagnosis.pattern_id,
            feedback_count,
            func.sum(case((Feedback.result == "effective", 1), else_=0)),
            func.sum(case((Feedback.result == "not_effective", 1), else_=0)),
        )
        # 진단 1건에 피드백은 최대 1개라서 조인해도 행이 늘지 않는다
        .join(Feedback, Feedback.diagnosis_id == Diagnosis.id)
        .where(Diagnosis.recorded_at.is_not(None))
        .group_by(Diagnosis.pattern_id)
        .order_by(feedback_count.desc(), Diagnosis.pattern_id.asc())
    )

    diagnosis_types = {pattern["pattern_id"]: pattern["diagnosis"] for pattern in get_patterns()}

    return [
        InsightOut(
            patternId=pattern_id,
            diagnosisType=diagnosis_types.get(pattern_id),
            feedbackCount=total,
            effectiveCount=effective,
            notEffectiveCount=not_effective,
        )
        for pattern_id, total, effective, not_effective in db.execute(statement)
    ]
