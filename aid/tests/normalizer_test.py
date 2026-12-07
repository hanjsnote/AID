import pytest

from aid.engine.direction import UP, DOWN
from aid.llm.normalizer import to_direction, merge_directions, RESPONSE_SCHEMA
from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS

# "up" 코드값이 상승 상수로 바뀌는지 확인
def test_converts_up():
    assert to_direction("up") == UP

# 하락 코드값 변환
def test_converts_down():
    assert to_direction("down") == DOWN

# 변동 없음은 None
def test_converts_unchanged():
    assert to_direction("unchanged") is None

# 모르는 코드값 거부
def test_rejects_unknown_code():
    with pytest.raises(ValueError, match="허용되지 않는 방향 코드"):
        to_direction("increase")

# 코드값 자체가 없으면 거부
def test_rejects_none():
    with pytest.raises(ValueError, match="허용되지 않는 방향 코드"):
        to_direction(None)

# 리스트가 딕셔너리로 바뀌고 코드값이 변환되는지 확인
# directions: 방향이 하나로 확정된 지표, conflicts: 방향이 겹친 지표 이름
def test_merges_list_into_dict():
    items = [
        {"metric": "클릭수", "direction": "up"},
        {"metric": "노출수", "direction": "unchanged"}
    ]

    directions, conflicts = merge_directions(items)

    assert directions == {"클릭수": UP, "노출수": None}
    assert conflicts == []

# 같은 지표에 같은 방향 언급하면 하나로
def test_merges_same_direction():
    items = [
        {"metric": "클릭수", "direction": "up"},
        {"metric": "클릭수", "direction": "up"}
    ]

    directions, conflicts = merge_directions(items)

    assert directions == {"클릭수": UP}
    assert conflicts == []

# 상반된 방향은 충돌
def test_reports_conflict():
    items = [
        {"metric": "클릭수", "direction": "up"},
        {"metric": "클릭수", "direction": "down"},
        {"metric": "노출수", "direction": "down"}
    ]

    directions, conflicts = merge_directions(items)

    assert directions == {"노출수": DOWN}
    assert conflicts == ["클릭수"]

# 변동 없음과 상승도 출돌
def test_reports_conflict_with_unchanged():
    items = [
        {"metric": "클릭수", "direction": "unchanged"},
        {"metric": "클릭수", "direction": "up"}
    ]

    directions, conflicts = merge_directions(items)

    assert directions == {}
    assert conflicts == ["클릭수"]

# 충돌한 지표는 다시 나와도 제외
def test_keeps_conflict_after_repeat():
    items = [
        {"metric": "클릭수", "direction": "up"},
        {"metric": "클릭수", "direction": "down"},
        {"metric": "클릭수", "direction": "up"}
    ]

    directions, conflicts = merge_directions(items)

    assert directions == {}
    assert conflicts == ["클릭수"]

# 빈 리스트 처리
def test_merges_empty_list():
    items = []

    directions, conflicts = merge_directions(items)

    assert directions == {}
    assert conflicts == []

# 스키마의 지표 목록은 metrics.py의 11개와 같다
def test_schema_metric_enum_matches_metrics():
    item = RESPONSE_SCHEMA["properties"]["directions"]["items"]

    assert item["properties"]["metric"]["enum"] == list(REQUIRED_METRICS + OPTIONAL_METRICS)

# 방향은 코드값 3개만
def test_schema_direction_enum():
    item = RESPONSE_SCHEMA["properties"]["directions"]["items"]

    assert item["properties"]["direction"]["enum"] == ["up", "down", "unchanged"]

# 바깥 객체의 strict 규칙
def test_schema_root_is_strict():

    assert RESPONSE_SCHEMA["additionalProperties"] is False
    assert set(RESPONSE_SCHEMA["required"]) == set(RESPONSE_SCHEMA["properties"])

# 항목 객체의 stric 규칙
def test_schema_item_is_strict():
    item = RESPONSE_SCHEMA["properties"]["directions"]["items"]

    assert item["additionalProperties"] is False
    assert set(item["required"]) == {"metric", "direction"}
