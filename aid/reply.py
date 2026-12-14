from dataclasses import dataclass
from openai import OpenAI

from aid.llm.chat import generate_reply
from aid.engine.pattern_engine import get_patterns, diagnose
from aid.engine.chat_flow import plan_reply, build_message
from aid.llm.extractor import extract_directions

# 대화 기록을 받아 답변 글을 만드는 파일 (/api/messages가 씀)

MAX_HISTORY = 20
MAX_CONTENT_LENGTH = 8000


@dataclass
class DiagnosisResult:
    """DB에 남길 진단 정보 (패턴 ID와 지표 방향만 담고, 패턴표 문구는 담지 않음)"""

    pattern_id: str
    directions: dict


@dataclass
class ReplyResult:
    """답변 글과, 진단이 나온 경우의 진단 정보"""

    text: str
    diagnosis: DiagnosisResult | None


def make_reply(
    history: list[dict[str, str]], extraction_history: list[dict[str, str]]
) -> ReplyResult:
    """대화에서 지표를 뽑고, 행동에 맞는 답변을 만든다. 패턴을 찾으면 진단 정보도 담는다
    지표는 extraction_history에서 뽑고, 일반 대화 답변은 history 전체를 보고 만든다"""
    extracted = extract_directions(OpenAI(), extraction_history)
    plan = plan_reply(extracted)

    if plan["action"] == "chat":
        return ReplyResult(text=generate_reply(history), diagnosis=None)

    result = None
    diagnosis = None
    if plan["action"] == "diagnose":
        result = diagnose(extracted["directions"], get_patterns())

        if result["status"] == "matched":
            diagnosis = DiagnosisResult(
                pattern_id=result["pattern"]["pattern_id"],
                directions=extracted["directions"],
            )

    text = build_message(plan, extracted["directions"], result)
    return ReplyResult(text=text, diagnosis=diagnosis)
