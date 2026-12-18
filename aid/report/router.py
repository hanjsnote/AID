import logging
import os

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from openai import OpenAIError
from sqlalchemy.orm import Session

from aid.auth.session import get_current_user
from aid.db.database import get_db
from aid.db.models import Diagnosis, Message, ReportAnalysis, User
from aid.engine.pattern_engine import get_patterns
from aid.messages.router import PostMessageResponse, to_message_out
from aid.report.compose import (
    build_payload,
    build_summary,
    diagnose_units,
    recordable_flags,
    with_recorded,
)
from aid.report.compute import analyze_report
from aid.report.opinion import attach_opinions, collect_materials, generate_opinions
from aid.report.pdf_reader import read_pdf
from aid.report.reader import TOO_LARGE_MESSAGE, ReportReadError, read_workbook
from aid.report.structure import ReportStructureError, interpret_structure
from aid.usage.limit import (
    CARD_POINTS,
    LIMIT_POINTS,
    REPORT_POINTS,
    UsageLimitError,
    spend,
)

# 엑셀 보고서를 올리면 읽기·GPT 구조 해석·계산·패턴 진단을 거쳐 결과를 저장하고 돌려주는 API 파일

router = APIRouter(prefix="/api/reports")

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_FILE_NAME_LENGTH = 255
UNSUPPORTED_FILE_MESSAGE = "엑셀(.xlsx)이나 PDF 파일만 올릴 수 있어요"
AI_FAILED_MESSAGE = "AI 답변 생성 실패"
TOO_MANY_CARDS_MESSAGE = "진단이 너무 많은 보고서라 결과를 보여 줄 수 없어요"

# 확장자별 읽기 함수
READERS = {".xlsx": read_workbook, ".pdf": read_pdf}

# 한국 표준시 (Windows에는 tzdata가 없어 ZoneInfo 대신 고정 시차를 씀)
KOREA_TZ = timezone(timedelta(hours=9))


def korea_today() -> date:
    """한국 시간 기준 오늘 날짜 (보고서의 연도 없는 날짜를 해석하는 기준)"""
    return datetime.now(KOREA_TZ).date()


def clean_file_name(raw: str | None) -> str:
    """올린 파일 이름에서 폴더 경로를 떼고 파일 이름만 남김 (없으면 빈 글자)"""
    if raw is None:
        return ""
    return raw.replace("\\", "/").split("/")[-1].strip()


@router.post("", status_code=201, response_model=PostMessageResponse)
def upload_report(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostMessageResponse:
    """엑셀 보고서를 분석해 질문(파일 이름)과 답변(요약+결과 카드)을 함께 저장하고 돌려줌
    GPT 호출이 끝난 뒤에만 DB에 쓰므로, 중간에 실패하면 아무것도 저장되지 않음"""
    name = clean_file_name(file.filename)
    extension = os.path.splitext(name)[1].lower()
    reader = READERS.get(extension)
    if reader is None:
        raise HTTPException(status_code=422, detail=UNSUPPORTED_FILE_MESSAGE)
    name = name[:MAX_FILE_NAME_LENGTH]

    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=422, detail=TOO_LARGE_MESSAGE)

    try:
        workbook = reader(data)
    except ReportReadError as error:
        raise HTTPException(status_code=422, detail=str(error))

    try:
        spend(current_user.id, REPORT_POINTS)
    except UsageLimitError as error:
        raise HTTPException(status_code=429, detail=str(error))

    try:
        report_map = interpret_structure(workbook)
    except ReportStructureError as error:
        raise HTTPException(status_code=422, detail=str(error))
    except OpenAIError as error:
        logger.error("OpenAI 호출 실패: %s", type(error).__name__)
        raise HTTPException(status_code=502, detail=AI_FAILED_MESSAGE)

    units = analyze_report(report_map, workbook, korea_today())
    results, skipped = diagnose_units(units, get_patterns())
    summary = build_summary(name, report_map, results, skipped)
    flags = recordable_flags(results)

    # 보여 줄 카드(매칭된 것, 참고용 전체 포함)만큼 점수를 더 뺀다
    shown = sum(1 for result in results if result.status == "matched")
    if REPORT_POINTS + shown * CARD_POINTS > LIMIT_POINTS:
        raise HTTPException(status_code=422, detail=TOO_MANY_CARDS_MESSAGE)
    if shown > 0:
        try:
            spend(current_user.id, shown * CARD_POINTS)
        except UsageLimitError as error:
            raise HTTPException(status_code=429, detail=str(error))

    # AI 의견도 GPT 호출이라 DB 쓰기 전에 끝낸다 (실패하면 opinion이 None이고 업로드는 계속됨)
    materials = collect_materials(report_map, workbook)
    opinion = generate_opinions(materials)

    # 여기부터 DB 쓰기 (commit은 맨 끝에 한 번)
    question = Message(user_id=current_user.id, role="user", content="📎 " + name)
    db.add(question)
    db.flush()  # 질문의 id가 답변보다 먼저 정해지게 함
    answer = Message(user_id=current_user.id, role="assistant", content=summary)
    db.add(answer)
    db.flush()  # 진단에 연결할 답변의 id를 확보함

    diagnoses: list[Diagnosis | None] = []
    for result, recordable in zip(results, flags):
        if not recordable:
            diagnoses.append(None)
            continue
        diagnosis = Diagnosis(
            user_id=current_user.id,
            message_id=answer.id,
            pattern_id=result.pattern["pattern_id"],
            directions=result.metrics.directions,
            source="report",
        )
        db.add(diagnosis)
        diagnoses.append(diagnosis)
    db.flush()  # 진단 id 확보

    ids = [diagnosis.id if diagnosis is not None else None for diagnosis in diagnoses]
    payload = build_payload(name, report_map, results, skipped, ids)
    payload = attach_opinions(payload, materials, opinion)
    db.add(
        ReportAnalysis(
            user_id=current_user.id,
            message_id=answer.id,
            file_name=name,
            payload=payload,
        )
    )
    db.commit()

    return PostMessageResponse(
        userMessage=to_message_out(question),
        assistantMessage=to_message_out(answer, report=with_recorded(payload, set())),
    )
