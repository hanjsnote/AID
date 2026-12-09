import json
from types import SimpleNamespace

from aid.engine.direction import UP, DOWN
from aid.llm.extractor import extract_directions, INSTRUCTIONS
from aid.llm.normalizer import RESPONSE_SCHEMA
from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS

# 지표 추출 함수가 LLM 응답을 제대로 정리하는지 확인하는 테스트


class FakeClient:
    """OpenAI 대신 정해 둔 결과를 돌려주는 가짜 클라이언트"""

    def __init__(self, result):
        self.result = result
        self.request = None
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        """받은 요청을 기록하고 정해 둔 결과를 JSON 글자로 돌려준다."""
        self.request = kwargs
        return SimpleNamespace(output_text=json.dumps(self.result))


# 노출 상승, 클릭 하락 응답이 엔진의 방향 값으로 바뀌는지 확인
def test_extracts_directions():
    client = FakeClient({
        "directions": [
            {"metric": "노출수", "direction": "up"},
            {"metric": "클릭수", "direction": "down"},
        ],
        "unresolved": [],
        "is_metric_update": True,
    })
    messages = [{"role": "user", "content": "노출은 늘고 클릭은 줄었어"}]

    result = extract_directions(client, messages)

    assert result == {
        "directions": {"노출수": UP, "클릭수": DOWN},
        "unresolved": [],
        "conflicts": [],
        "is_metric_update": True,
    }

# 클릭수가 상승, 하락 둘 다 오면 충돌로 빠지는지 확인
def test_reports_conflict_from_llm():
    client = FakeClient({
        "directions": [
            {"metric": "클릭수", "direction": "up"},
            {"metric": "클릭수", "direction": "down"},
        ],
        "unresolved": [],
        "is_metric_update": True,
    })
    messages = [{"role": "user", "content": "클릭은 늘고 클릭은 줄었어"}]

    result = extract_directions(client, messages)

    assert result == {
        "directions": {},
        "unresolved": [],
        "conflicts": ["클릭수"],
        "is_metric_update": True,
    }

# 해석 못 한 표현이 그대로 전달되는지 확인
def test_keeps_unresolved():
    client = FakeClient({
        "directions": [],
        "unresolved": ["반응이 별로"],
        "is_metric_update": True,
    })
    messages = [{"role": "user", "content": "반응이 별로"}]

    result = extract_directions(client, messages)

    assert result == {
        "directions": {},
        "unresolved": ["반응이 별로"],
        "conflicts": [],
        "is_metric_update": True,
    }

# 대화 3개를 넣으면 3개 모두 LLM에 넘어가는지 확인
def test_sends_all_messages():
    client = FakeClient({
        "directions": [],
        "unresolved": [],
        "is_metric_update": True,
    })
    messages = [
        {"role": "user", "content": "노출은 늘었어"},
        {"role": "assistant", "content": "클릭은 어땠어?"},
        {"role": "user", "content": "줄었어"},
    ]

    extract_directions(client, messages)

    assert client.request["input"] == messages

# 정해진 스키마를 강제해서 요청하는지 확인
def test_requests_strict_schema():
    client = FakeClient({
        "directions": [], 
        "unresolved": [],
        "is_metric_update": True,
    })
    messages = [{"role": "user", "content": "노출은 늘었어"}]

    extract_directions(client, messages)

    request_format = client.request["text"]["format"]
    assert request_format["strict"] is True
    assert request_format["schema"] == RESPONSE_SCHEMA

# LLM이 지표를 새로 알려 준 말이 아니라고 답하면 그 값이 결과에 그대로 담기는지 확인
def test_keeps_is_metric_update():
    client = FakeClient({
        "directions": [{"metric": "클릭수", "direction": "up"}],
        "unresolved": [],
        "is_metric_update": False,
    })
    messages = [
        {"role": "user", "content": "클릭은 올랐어"},
        {"role": "assistant", "content": "알겠어요"},
        {"role": "user", "content": "클릭이 오르면 어떻게 돼?"},
    ]

    result = extract_directions(client, messages)

    assert result["is_metric_update"] is False

# 스키마가 LLM에게 is_metric_update를 반드시 답하게 하는지 확인
def test_schema_requires_is_metric_update():

    assert "is_metric_update" in RESPONSE_SCHEMA["required"]
    assert RESPONSE_SCHEMA["properties"]["is_metric_update"]["type"] == "boolean"

# 추출 지시문에 필수 지표 6개의 이름이 모두 들어 있는지 확인
def test_instructions_include_required_metrics():
    for metric in REQUIRED_METRICS:
        assert metric in INSTRUCTIONS

# 추출 지시문에 선택 지표 5개의 이름이 모두 들어 있는지 확인
def test_instructions_include_optional_metrics():
    for metric in OPTIONAL_METRICS:
        assert metric in INSTRUCTIONS

# 추출할 때 이 지시문을 그대로 LLM에 보내는지 확인
def test_sends_instructions():
    client = FakeClient({
            "directions": [{"metric": "클릭수", "direction": "up"}],
            "unresolved": [],
            "is_metric_update": False,
    })
    messages = [
            {"role": "user", "content": "클릭이 상승했어"},
    ]

    extract_directions(client, messages)
    
    assert client.request["instructions"] == INSTRUCTIONS