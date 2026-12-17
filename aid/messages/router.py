import logging

from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response
from openai import OpenAIError
from pydantic import BaseModel, StringConstraints
from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session

from aid.auth.session import get_current_user
from aid.db.database import get_db
from aid.db.models import Diagnosis, Message, ReportAnalysis, User
from aid.engine.chat_flow import NO_MATCH_MESSAGE
from aid.reply import MAX_CONTENT_LENGTH, MAX_HISTORY, make_reply
from aid.report.compose import with_recorded
from aid.usage.limit import CHAT_POINTS, UsageLimitError, spend

# 로그인한 사용자의 대화를 불러오고, 저장하고, 지우는 API를 모아 둔 파일

router = APIRouter(prefix="/api/messages")

logger = logging.getLogger(__name__)


class MessageCreate(BaseModel):
    """새 질문을 보낼 때의 데이터 (앞뒤 공백을 지운 뒤 길이를 검사)"""

    content: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_CONTENT_LENGTH),
    ]


class MessageDiagnosisOut(BaseModel):
    """답변에 연결된 진단 정보 (recorded는 실행 목록에 추가했는지)"""

    id: int
    recorded: bool


class MessageOut(BaseModel):
    """화면에 돌려주는 대화 한 줄"""

    id: int
    role: str
    content: str
    createdAt: datetime
    diagnosis: MessageDiagnosisOut | None
    report: dict[str, Any] | None = None


class PostMessageResponse(BaseModel):
    """새로 저장한 질문과 답변"""

    userMessage: MessageOut
    assistantMessage: MessageOut


def to_message_out(
    message: Message,
    diagnosis: Diagnosis | None = None,
    report: dict[str, Any] | None = None,
) -> MessageOut:
    """DB의 메시지를 응답 모양으로 바꿈 (시각에 timezone이 없으면 UTC를 붙임)
    연결된 진단이 있으면 진단 id와 추가 여부도, 보고서 결과 카드(report)가 있으면 그대로 담음"""
    created_at = message.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    diagnosis_out = None
    if diagnosis is not None:
        diagnosis_out = MessageDiagnosisOut(
            id=diagnosis.id, recorded=diagnosis.recorded_at is not None
        )

    return MessageOut(
        id=message.id,
        role=message.role,
        content=message.content,
        createdAt=created_at,
        diagnosis=diagnosis_out,
        report=report,
    )


def build_history(
    db: Session, user_id: int, question: str
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """내 최근 대화를 오래된 순으로 놓고 새 질문을 붙여, LLM에 넘길 기록 2개를 만듦
    첫째는 일반 대화용(최근 대화 전부), 둘째는 지표 추출용(마지막 진단 결과 답변 뒤부터)"""
    recent = db.scalars(
        select(Message)
        .where(Message.user_id == user_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(MAX_HISTORY - 1)
    ).all()

    assistant_ids = [message.id for message in recent if message.role == "assistant"]
    diagnosed_ids = set(
        db.scalars(select(Diagnosis.message_id).where(Diagnosis.message_id.in_(assistant_ids)))
    )
    # 보고서 결과 답변은 진단이 0건이어도 끝 지점
    report_ids = set(
        db.scalars(
            select(ReportAnalysis.message_id).where(ReportAnalysis.message_id.in_(assistant_ids))
        )
    )

    history = []
    extraction_start = 0
    for message in reversed(recent):
        content = message.content
        if message.role == "assistant":
            content = content[:MAX_CONTENT_LENGTH]
        history.append({"role": message.role, "content": content})

        # 진단 결과 답변이면 그 진단은 끝났으므로, 추출용 기록은 그다음부터 시작
        if message.role == "assistant" and (
            message.id in diagnosed_ids
            or message.id in report_ids
            or content.startswith(NO_MATCH_MESSAGE)
        ):
            extraction_start = len(history)

    history.append({"role": "user", "content": question})
    return history, history[extraction_start:]


def recorded_diagnosis_ids(db: Session, payloads: list[dict]) -> set[int]:
    """보고서 카드들이 가리키는 진단 중 실행 목록에 추가된 것의 id 집합을 돌려줌 (쿼리 1번)"""
    diagnosis_ids = [
        card["diagnosisId"]
        for payload in payloads
        for card in payload["cards"]
        if card["diagnosisId"] is not None
    ]
    if not diagnosis_ids:
        return set()
    return set(
        db.scalars(
            select(Diagnosis.id).where(
                Diagnosis.id.in_(diagnosis_ids), Diagnosis.recorded_at.is_not(None)
            )
        )
    )


@router.get("")
def get_messages(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MessageOut]:
    """내 대화 전체를 오래된 순으로 돌려줌
    채팅 진단만 diagnosis로 붙이고, 보고서 메시지에는 카드 묶음(report)을 붙임"""
    # 보고서 진단은 한 메시지에 여러 개라 조인에서 빼야 메시지가 반복되지 않음
    rows = db.execute(
        select(Message, Diagnosis)
        .outerjoin(
            Diagnosis,
            and_(Diagnosis.message_id == Message.id, Diagnosis.source == "chat"),
        )
        .where(Message.user_id == current_user.id)
        .order_by(Message.created_at, Message.id)
    ).all()
    if not rows:
        return []

    message_ids = [message.id for message, _ in rows]
    payloads = {
        message_id: payload
        for message_id, payload in db.execute(
            select(ReportAnalysis.message_id, ReportAnalysis.payload).where(
                ReportAnalysis.message_id.in_(message_ids)
            )
        )
    }

    recorded_ids = recorded_diagnosis_ids(db, list(payloads.values()))

    return [
        to_message_out(
            message,
            diagnosis,
            report=with_recorded(payloads[message.id], recorded_ids)
            if message.id in payloads
            else None,
        )
        for message, diagnosis in rows
    ]


@router.post("", status_code=201)
def post_message(
    body: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostMessageResponse:
    """새 질문의 답변을 만들고, 성공하면 질문과 답변(진단이 있으면 진단도)을 함께 저장해 돌려줌"""
    try:
        spend(current_user.id, CHAT_POINTS)
    except UsageLimitError as error:
        raise HTTPException(status_code=429, detail=str(error))

    history, extraction_history = build_history(db, current_user.id, body.content)

    try:
        reply = make_reply(history, extraction_history)
    except OpenAIError as error:
        logger.error("OpenAI 호출 실패: %s", type(error).__name__)
        raise HTTPException(status_code=502, detail="AI 답변 생성 실패")

    question = Message(user_id=current_user.id, role="user", content=body.content)
    answer = Message(user_id=current_user.id, role="assistant", content=reply.text)

    db.add(question)
    db.flush()  # 질문의 id가 답변보다 먼저 정해지게 함
    db.add(answer)
    db.flush()  # 진단에 연결할 답변의 id를 확보함

    diagnosis = None
    if reply.diagnosis is not None:
        diagnosis = Diagnosis(
            user_id=current_user.id,
            message_id=answer.id,
            pattern_id=reply.diagnosis.pattern_id,
            directions=reply.diagnosis.directions,
            source="chat",
        )
        db.add(diagnosis)

    db.commit()

    return PostMessageResponse(
        userMessage=to_message_out(question),
        assistantMessage=to_message_out(answer, diagnosis),
    )


@router.delete("", status_code=204)
def delete_messages(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """내 대화 전체와 보고서 분석 결과를 지움 (진단 기록은 남음)"""
    db.execute(delete(ReportAnalysis).where(ReportAnalysis.user_id == current_user.id))
    db.execute(delete(Message).where(Message.user_id == current_user.id))
    db.commit()
    return Response(status_code=204)
