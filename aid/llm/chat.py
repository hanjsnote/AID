from openai import OpenAI

# 대화 목록을 OpenAI에 보내 답변을 만드는 파일

MODEL = "gpt-6-luna"
SYSTEM_PROMPT = "당신은 AID 마케팅 분석 어시스턴트입니다. 한국어로 간결하게 답변하세요."


def generate_reply(messages: list[dict[str, str]]) -> str:
    """대화 목록을 보내고 AI의 답변 글을 받아옴"""
    client = OpenAI()
    response = client.responses.create(
        model=MODEL,
        instructions=SYSTEM_PROMPT,
        input=messages,
        reasoning={"effort": "low"},
        store=False,
    )
    return response.output_text