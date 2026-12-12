from openai import OpenAI

from aid.llm.chat import generate_reply
from aid.engine.pattern_engine import get_patterns, diagnose
from aid.engine.chat_flow import plan_reply, build_message
from aid.llm.extractor import extract_directions

# 대화 기록을 받아 답변 글을 만드는 파일 (/api/chat과 /api/messages가 함께 씀)

MAX_HISTORY = 20
MAX_CONTENT_LENGTH = 8000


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
