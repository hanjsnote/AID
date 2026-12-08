import pytest
from aid.engine.direction import UP, DOWN
from aid.engine.normalize_validate import validate_normalized

# directions = LLM이 확실하다고 판단한 지표들의 방향 딕셔너리, unresolved = 모호한 표현등으로 11개 지표중 하나로 정하지 못한 표현 
# 정상 결과는 예외 없이 통과한다.
def test_valid_result_passes():
    result = {
        "directions": {"클릭수": UP, "CPC": DOWN, "노출수": None},
        "unresolved": ["유입"],
        "is_metric_update": True,
    }
    validate_normalized(result)

# is_metric_update가 True/False가 아니라 글자 "false"로 오면 막는지 확인
def test_rejects_non_bool_metric_update():
    result = {
        "directions": {"클릭수": UP},
        "unresolved": [],
        "is_metric_update": "false",
    }
    with pytest.raises(ValueError):
        validate_normalized(result)

# 알 수 없는 지표 이름을 거부하는지 확인한다
def test_rejects_unknown_metric_name():
    result = {
        "directions": {"노출": UP},
        "unresolved": [],
    }
    with pytest.raises(ValueError):
        validate_normalized(result)

# 방향 값이 UP/DOWN/None이 아니면 거부하는지
def test_rejects_invalid_direction_value():
    result = {
        "directions": {"클릭수": "up"},
        "unresolved": [],
    }
    with pytest.raises(ValueError):
        validate_normalized(result)

# unresolved 키가 없으면 거부하는지
def test_rejects_missing_key():
    result = {
        "directions": {"클릭수": UP},
    }
    with pytest.raises(ValueError):
        validate_normalized(result)

# unresolved 안에 문자열이 아닌 값이 있으면 거부하는지
def test_rejects_non_string_unresolved():
    result = {
        "directions": {},
        "unresolved": [1],
    }
    with pytest.raises(ValueError):
        validate_normalized(result)

# 결과 자체가 딕셔너리가 아니면 거부
def test_rejects_non_dict_result():
    result = ["클릭수"]
    with pytest.raises(ValueError):
        validate_normalized(result)

# directions가 딕셔너리가 아니면 거부
def test_rejects_non_dict_directions():
    result = {
        "directions": ["클릭수"],
        "unresolved": [],
    }
    with pytest.raises(ValueError):
        validate_normalized(result)

# unresolved가 리스트가 아니면 거부
def test_rejects_non_list_unresolved():
    result = {
        "directions": {},
        "unresolved": "유입",
    }
    with pytest.raises(ValueError):
        validate_normalized(result)

# 결과 자체가 딕셔너리가 아니면 거부 (딕셔너리 검사 메시지로 확인)
def test_rejects_non_dict_result():
    result = ["클릭수"]
    with pytest.raises(ValueError, match="결과는 딕셔너리"):
        validate_normalized(result)