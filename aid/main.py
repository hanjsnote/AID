from dotenv import load_dotenv
from openai import OpenAI

# .env 파일의 환경변수 불러오기
load_dotenv()

# OpenAI API 클라이언트 생성
client = OpenAI()

def main():
    print("===== AID 마케팅 AI 챗봇 =====")

    while True:
        user_input = input("\n질문을 입력하세요: ")

        if user_input == ("종료"):
            break

        response = client.responses.create(
            model="gpt-5.4-mini",
            input=user_input
        )

        print("\n===== AI 답변 =====")
        print(response.output_text)

if __name__ == "__main__":
    main()