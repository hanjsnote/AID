from dotenv import load_dotenv
from openai import OpenAI

# .env 파일의 환경변수 불러오기
load_dotenv()

# OpenAI API 클라이언트 생성
client = OpenAI()

# 시스템 프롬프트 정의
SYSTEM_PROMPT = "당신은 AID 마케팅 분석 어시스턴트입니다. 한국어로 간결하게 답변하세요."

def main():
    print("===== AID 마케팅 AI 챗봇 =====")

    # 지금까지의 대화를 담는 리스트
    messages = []

    while True:
        user_input = input("\n질문을 입력하세요: ")

        if user_input == ("종료"):
            break

        # 1. 사용자 질문을 기록에 추가
        messages.append({"role": "user", "content": user_input})

        # 2. OpenAI API를 사용하여 답변 생성
        response = client.responses.create(
            model="gpt-5.4-mini",
            instructions=SYSTEM_PROMPT,
            input=messages,
        )

        answer = response.output_text

        # 3. AI 답변을 기록에 추가
        messages.append({"role": "assistant", "content": answer})

        print("\n===== AI 답변 =====")
        print(answer)

if __name__ == "__main__":
    main()