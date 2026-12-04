import math
import os
import secrets
import threading
import time

from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# 프론트의 요청을 받아 답장을 돌려주는 서버 파일

load_dotenv()

app = FastAPI()

MAX_ATTEMPTS = 10
LOCK_SECONDS = 20 * 60
DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"

failed_counts: dict[str, int] = {}
locked_until: dict[str, float] = {}
attempts_lock = threading.Lock()

class ChatRequest(BaseModel):
    """프론트가 보내는 요청 데이터"""

    message: str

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

@app.post("/api/chat")
def chat(request: ChatRequest, http_request: Request, x_app_password: str = Header(default="")) -> ChatResponse:
    """비밀번호를 확인한 뒤 받은 메시지를 그대로 답장으로 돌려줌"""
    check_password(x_app_password, get_client_ip(http_request))
    return ChatResponse(reply=request.message)

@app.post("/api/auth", status_code=204)
def auth(http_request: Request, x_app_password: str = Header(default="")) -> None:
    """비밀번호가 맞는지만 확인"""
    check_password(x_app_password, get_client_ip(http_request))

# 빌드한 화면 파일이 있으면 "/" 주소에서 제공
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=DIST_DIR, html=True), name="frontend")