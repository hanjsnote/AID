import os

from dotenv import load_dotenv
from openai import OpenAI

# .env 파일의 환경변수 불러오기
load_dotenv()

# 환경변수에서 API 키 읽기
api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise ValueError("OPENAI_API_KEY가 설정되지 않았습니다. .env 파일을 확인하세요.")

# OpenAI API 클라이언트 생성
client = OpenAI(api_key=api_key)

# GPT에 간단한 테스트 요청 보내기
response = client.responses.create(
    model="gpt-5.4-mini",
    input="한국어로 'marketing-ai API 연결 성공'이라고 답해 줘."
)

# GPT 응답 출력
print(response.output_text)
