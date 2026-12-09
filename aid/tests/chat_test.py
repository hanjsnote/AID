import json
from types import SimpleNamespace

from aid.engine.metrics import REQUIRED_METRICS
from aid.llm.chat import SYSTEM_PROMPT,generate_reply

# 일반 대화 답변 함수 테스트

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


# 일반 대화 지시문에 필수 지표 6개의 이름이 모두 들어 있는지 확인
def test_system_prompt_includes_required_metrics():
    for metric in REQUIRED_METRICS:
        assert metric in SYSTEM_PROMPT

# 일반 대화 답변을 만들 때 이 지시문을 그대로 보내는지 확인
def test_generate_reply_sends_system_prompt(monkeypatch):
    client = FakeClient("가짜 답변")
    monkeypatch.setattr("aid.llm.chat.OpenAI", lambda: client)

    messages = [{"role": "user", "content": "오늘 서울 날씨 어떄?"}]

    generate_reply(messages)

    assert client.request["instructions"] == SYSTEM_PROMPT
