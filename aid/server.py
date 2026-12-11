import math
import os
import secrets
import threading
import time
import logging

from typing import Literal
from openai import OpenAI, OpenAIError
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from contextlib import asynccontextmanager

from aid.llm.chat import generate_reply
from aid.engine.pattern_engine import get_patterns, diagnose
from aid.engine.chat_flow import plan_reply, build_message
from aid.llm.extractor import extract_directions
from aid.db.database import init_db

# 프론트의 요청을 받아 답장을 돌려주는 서버 파일

load_dotenv()

def is_docs_enabled() -> bool:
    """ENABLE_DOCS가 "ture"일 때만 API 문서 화면(/docs)을 켠다"""
    return os.getenv("ENABLE_DOCS") == "true"

@asynccontextmanager
async def lifespan(app: FastAPI):
    """서버가 켜질 때 패턴표를 미리 읽고, DB에 없는 테이블을 만든다"""
    get_patterns()
    init_db()
    yield

DOCS_ENABLED = is_docs_enabled()

app = FastAPI(
    lifespan=lifespan,
    docs_url="/docs" if DOCS_ENABLED else None,
    redoc_url=None,
    openapi_url="/openapi.json" if DOCS_ENABLED else None,
)

MAX_ATTEMPTS = 10
LOCK_SECONDS = 20 * 60
DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
MAX_HISTORY = 20
MAX_CONTENT_LENGTH = 8000

logger = logging.getLogger(__name__)
failed_counts: dict[str, int] = {}
locked_until: dict[str, float] = {}
attempts_lock = threading.Lock()

class Message(BaseModel):
    """대화 한 줄 (누가 무슨 말을 했는지)"""

    role: Literal["user", "assistant"]
    content: str = Field(max_length=MAX_CONTENT_LENGTH)

class ChatRequest(BaseModel):
    """프론트가 보내는 요청 데이터"""

    messages: list[Message] = Field(min_length=1)

class ChatResponse(BaseModel):
    """서버가 돌려주는 응답 데이터"""

    reply: str

def get_client_ip(request: Request) -> str:
    """접속자의 IP를 꺼냄 (배포 서버에서는 Cloudflare가 넣어 주는 값을 사용)"""
    cloudflare_ip = request.headers.get("cf-connecting-ip")
    if cloudflare_ip:
        return cloudflare_ip
    if request.client is None:
        return "unknown"
    return request.client.host

def locked_error(seconds: float) -> HTTPException:
    """제한 중일 때 돌려줄 429 에러를 만듦"""
    return HTTPException(status_code=429, detail={"retryAfter": math.ceil(seconds)})

def check_password(password: str, ip: str) -> None:
    """비밀번호를 확인하고, IP별로 틀린 횟수를 제한"""
    expected = os.getenv("APP_PASSWORD")

    if not expected:
        raise HTTPException(status_code=500, detail="서버에 비밀번호가 설정되지 않음")

    with attempts_lock:
        now = time.monotonic()

        if ip in locked_until:
            if now < locked_until[ip]:
                raise locked_error(locked_until[ip] - now)
            del locked_until[ip]

        if secrets.compare_digest(password.encode(), expected.encode()):
            failed_counts.pop(ip, None)
            return

        count = failed_counts.get(ip, 0) + 1

        if count >= MAX_ATTEMPTS:
            failed_counts.pop(ip, None)
            locked_until[ip] = now + LOCK_SECONDS
            raise locked_error(LOCK_SECONDS)

        failed_counts[ip] = count
        raise HTTPException(status_code=401, detail={"remaining": MAX_ATTEMPTS - count})

def make_reply(history: list[dict[str, str]]) -> str:
    """대화에서 지표를 뽑고, 행동에 맞는 답변 글을 만든다"""
    extracted = extract_directions(OpenAI(), history)
    plan = plan_reply(extracted)

    if plan["action"] == "chat":
        return generate_reply(history)

    result = None
    if plan["action"] == "diagnose":
        result = diagnose(extracted["directions"], get_patterns())

    return build_message(plan, extracted["directions"], result)


@app.post("/api/chat")
def chat(request: ChatRequest, http_request: Request, x_app_password: str = Header(default="")) -> ChatResponse:
    """비밀번호를 확인한 뒤 최근 대화를 보내 AI 답변을 돌려줌"""
    check_password(x_app_password, get_client_ip(http_request))
    recent = request.messages[-MAX_HISTORY:]
    history = [message.model_dump() for message in recent]

    try:
        reply = make_reply(history)
    except OpenAIError as error:
        logger.error("OpenAI 호출 실패: %s", type(error).__name__)
        raise HTTPException(status_code=502, detail="AI 답변 생성 실패")

    return ChatResponse(reply=reply)

@app.post("/api/auth", status_code=204)
def auth(http_request: Request, x_app_password: str = Header(default="")) -> None:
    """비밀번호가 맞는지만 확인"""
    check_password(x_app_password, get_client_ip(http_request))

# 빌드한 화면 파일이 있으면 "/" 주소에서 제공
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=DIST_DIR, html=True), name="frontend")