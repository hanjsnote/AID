import logging

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from openai import OpenAIError
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from aid.auth.session import get_current_user
from aid.db.database import get_db
from aid.db.models import Diagnosis, Message, User
from aid.reply import MAX_CONTENT_LENGTH, MAX_HISTORY, make_reply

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


class PostMessageResponse(BaseModel):
    """새로 저장한 질문과 답변"""

    userMessage: MessageOut
    assistantMessage: MessageOut


def to_message_out(message: Message, diagnosis: Diagnosis | None = None) -> MessageOut:
    """DB의 메시지를 응답 모양으로 바꿈 (시각에 timezone이 없으면 UTC를 붙임)
    연결된 진단이 있으면 진단 id와 추가 여부도 담음"""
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
    )


def build_history(db: Session, user_id: int, question: str) -> list[dict[str, str]]:
    """내 최근 대화를 오래된 순으로 놓고 새 질문을 붙여, LLM에 넘길 기록을 만듦"""
    recent = db.scalars(
        select(Message)
        .where(Message.user_id == user_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(MAX_HISTORY - 1)
    ).all()

    history = []
    for message in reversed(recent):
        content = message.content
        if message.role == "assistant":
            content = content[:MAX_CONTENT_LENGTH]
        history.append({"role": message.role, "content": content})

    history.append({"role": "user", "content": question})
    return history


@router.get("")
def get_messages(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MessageOut]:
    """내 대화 전체를 오래된 순으로 돌려줌"""
    rows = db.execute(
        select(Message, Diagnosis)
        .outerjoin(Diagnosis, Diagnosis.message_id == Message.id)
        .where(Message.user_id == current_user.id)
        .order_by(Message.created_at, Message.id)
    )
    return [to_message_out(message, diagnosis) for message, diagnosis in rows]


@router.post("", status_code=201)
def post_message(
    body: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostMessageResponse:
    """새 질문의 답변을 만들고, 성공하면 질문과 답변(진단이 있으면 진단도)을 함께 저장해 돌려줌"""
    history = build_history(db, current_user.id, body.content)

    try:
        reply = make_reply(history)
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
    """내 대화 전체를 지움 (진단 기록은 남음)"""
    db.execute(delete(Message).where(Message.user_id == current_user.id))
    db.commit()
    return Response(status_code=204)
