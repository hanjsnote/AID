import pytest

from aid.engine.direction import UP, DOWN
from aid.llm.normalizer import to_direction, merge_directions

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
