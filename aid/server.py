from fastapi import FastAPI
from pydantic import BaseModel

# 프론트의 요청을 받아 답장을 돌려주는 서버 파일

app = FastAPI()

class ChatRequest(BaseModel):
    """프론트가 보내는 요청 데이터"""

    message: str

class ChatResponse(BaseModel):
    """서버가 돌려주는 응답 데이터"""

    reply: str

@app.post("/api/chat")
def chat(request: ChatRequest) -> ChatResponse:
    """받은 메시지를 그대로 답장으로 돌려줌"""
    return ChatResponse(reply=request.message) 