import json

from aid.engine.normalize_validate import validate_normalized
from aid.llm.chat import MODEL
from aid.llm.normalizer import RESPONSE_SCHEMA, merge_directions

# 사용자의 대화에서 광고 지표의 변화 방향을 뽑아내는 파일

INSTRUCTIONS = """
너는 대화에서 광고 지표의 변화 방향을 추출한다.
- 사용자가 직접 말한 지표만 담는다. 말하지 않은 지표는 만들거나 추측하지 않는다.
- assistant의 말은 사용자의 답이 무엇을 가리키는지 이해할 때만 참고한다.
- 여러 메시지에 나눠 말한 내용은 합친다.
- 사용자가 분명하게 정정하면 나중 값만 담는다. 정정인지 불분명하면 둘 다 담는다.
- 가정이나 질문("클릭이 오르면 어떻게 돼?")은 담지 않는다.
- 방향이 모호한 표현과, 방향 없이 수치만 말한 표현은 unresolved에 담는다.
- is_metric_update: 사용자의 마지막 말이 지표 변화를 새로 알려 주거나, 정정하거나, assistant의 되묻기에 답한 것이면 true. 질문·가정·인사 같은 일반 대화면 false.
"""


def extract_directions(client, messages):
    """대화를 LLM에 보내 지표별 방향, 해석 못 한 표현, 충돌한 지표를 돌려준다."""

    response = client.responses.create(
        model=MODEL,
        instructions=INSTRUCTIONS,
        input=messages,
        text={
            "format": {
                "type": "json_schema",
                "name": "metric_directions",
                "strict": True,
                "schema": RESPONSE_SCHEMA,
            }
        },
        reasoning={"effort": "low"},
        store=False,
    )

    data = json.loads(response.output_text)
    directions, conflicts = merge_directions(data["directions"])

    result = {
        "directions": directions,
        "unresolved": data["unresolved"],
        "conflicts": conflicts,
        "is_metric_update": data["is_metric_update"],
    }
    validate_normalized(result)

    return result