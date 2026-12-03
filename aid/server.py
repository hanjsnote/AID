import os
import secrets

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

# 프론트의 요청을 받아 답장을 돌려주는 서버 파일

load_dotenv()

app = FastAPI()

class ChatRequest(BaseModel):
    """프론트가 보내는 요청 데이터"""

    message: str

class ChatResponse(BaseModel):
    """서버가 돌려주는 응답 데이터"""

    reply: str

def check_password(password: str) -> None:
    """요청의 비밀번호가 서버 설정과 같은지 확인"""
    expected = os.getenv("APP_PASSWORD")

    if not expected:
        raise HTTPException(status_code=500, detail="서버에 비밀번호가 설정되지 않음")

    if not secrets.compare_digest(password.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="비밀번호가 틀림")

@app.post("/api/chat")
def chat(request: ChatRequest, x_app_password: str = Header(default="")) -> ChatResponse:
    """비밀번호를 확인한 뒤 받은 메시지를 그대로 답장으로 돌려줌"""
    check_password(x_app_password)
    return ChatResponse(reply=request.message)

@app.post("/api/auth", status_code=204)
def auth(x_app_password: str = Header(default="")) -> None:
    """비밀번호가 맞는지만 확인"""
    check_password(x_app_password)