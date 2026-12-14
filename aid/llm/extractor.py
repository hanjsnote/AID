import json

from aid.engine.normalize_validate import validate_normalized
from aid.llm.chat import MODEL
from aid.llm.normalizer import RESPONSE_SCHEMA, merge_directions
from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS

# 사용자의 대화에서 광고 지표의 변화 방향을 뽑아내는 파일

REQUIRED_TEXT = ", ".join(REQUIRED_METRICS)
OPTIONAL_TEXT = ", ".join(OPTIONAL_METRICS)

INSTRUCTIONS = f"""
너는 대화에서 광고 지표의 변화 방향을 추출한다.

[지표]
- 필수 지표 6개: {REQUIRED_TEXT}
- 선택 지표 5개: {OPTIONAL_TEXT}
- 지표 이름을 하나씩 말하지 않고 "필수 지표 전부", "필수 6개 모두"처럼 묶어서 말하면 필수 지표 6개를 가리킨다.

[담는 규칙]
- 받은 대화는 이번 진단 요청에 해당하는 대화다. 이전 진단 결과까지의 대화는 서비스가 잘라서 보낸다.
- directions에는 받은 대화에서 사용자가 말한 지표를 모두 담는다. 마지막 말에 나온 지표만 담지 않는다.
  예: 앞에서 필수 6개를 말하고 마지막 말에서 도달수만 말했으면 7개를 모두 담는다.
- 사용자가 "처음부터 다시", "앞에 말한 건 무시해"처럼 새로 시작한다고 하면, 그 말과 그 뒤에 말한 지표만 담는다.
- assistant의 "이해한 지표:" 목록은 사용자가 앞에서 말한 지표를 정리한 것이다. 이전 지표를 확인할 때 참고한다.
- assistant가 되물은 내용은 사용자의 짧은 답("내렸어")이 어떤 지표를 가리키는지 알 때 참고한다.
- 사용자가 말하지 않은 지표는 만들거나 추측하지 않는다.
- 사용자가 분명하게 정정하면 나중 값만 담는다. 정정인지 불분명하면 둘 다 담는다.
- 가정이나 질문("클릭이 오르면 어떻게 돼?")은 담지 않는다.
- 방향이 모호한 표현과, 방향 없이 수치만 말한 표현은 unresolved에 담는다.

[is_metric_update]
- 사용자의 마지막 말이 지표 변화를 새로 알려 주거나, 정정하거나, assistant의 되묻기에 답한 것이면 true.
- 질문·가정·인사 같은 일반 대화면 false.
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