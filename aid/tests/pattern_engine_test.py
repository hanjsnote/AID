import pytest
from aid.engine.pattern_engine import (
    REQUIRED_METRICS,
    OPTIONAL_METRICS,
    diagnose,
    validate_patterns,
    get_patterns,
)

DOWN = "↓ 하락"
UP = "↑ 상승"
NONE = "미포함"


# 선택 지표가 의도적으로 미포함된 경우를 테스트하기 위한 함수
def make_pattern(pattern_id, required, optional=None):
    optional = optional or {}
    optional_directions = {m: optional.get(m, NONE) for m in OPTIONAL_METRICS}
    return {
        "pattern_id": pattern_id,
        "required_directions": dict(zip(REQUIRED_METRICS, required)),
        "optional_directions": optional_directions,
        "selected_metric_count": sum(
            1 for v in optional_directions.values() if v != NONE
        ),
        "diagnosis": "테스트 진단",
        "insight": "테스트 인사이트",
        "recommended_action": "테스트 실행 업무",
        "validation_metric": "테스트 검증 지표",
    }


# 필수 지표가 모두 하락이고 선택 지표가 없는 경우
def test_all_down_without_optional_is_matched():
    patterns = [make_pattern("T-1", [DOWN] * 6)]
    input_directions = dict(zip(REQUIRED_METRICS, [DOWN] * 6))

    result = diagnose(input_directions, patterns)

    assert result["status"] == "matched"
    assert result["pattern"]["pattern_id"] == "T-1"


# 선택 지표에 값이 있을 때도 정확히 비교되는지 확인
def test_optional_metrics_with_values_are_matched():
    required = [UP, UP, DOWN, DOWN, UP, DOWN] # 노출↑ 클릭↑ CPC↓ 매체비↓ CTR↑ CPM↓
    patterns = [
        make_pattern("T-2", required, {"전환수": DOWN, "CPA": DOWN}),
        make_pattern("T-3", required, {"전환수": DOWN, "CPA": UP}),
        make_pattern("T-4", required),
    ]
    input_directions = dict(zip(REQUIRED_METRICS, required))
    input_directions["전환수"] = DOWN
    input_directions["CPA"] = DOWN

    result = diagnose(input_directions, patterns)

    assert result["status"] == "matched"
    assert result["pattern"]["pattern_id"] == "T-2"


# 필수 지표 6개 중 하나(CPM)가 입력에 아예 없을때 diagnose가 에러 없이 insufficient 상태를 반환하는지 확인
def test_missing_required_metric_is_insufficient():
    patterns = [make_pattern("T-5", [DOWN] * 6)]
    input_directions = dict(zip(REQUIRED_METRICS, [DOWN] * 6))
    del input_directions["CPM"]

    result = diagnose(input_directions, patterns)

    assert result["status"] == "insufficient"
    assert result["missing_metrics"] == ["CPM"]


# 곱셈 관계상 불가능한 조합(노출↑ 클릭↓인데 CTR↑)이 들어왔을 때, diagnose가 에러 없이 no_match를 돌려주는지 확인
def test_impossible_combination_is_no_match():
    # 노출↑ 클릭↓ CPC↓ 매체비↓ CTR↑ CPM↓ (노출↑ 클릭↓인데 CTR↑ = 불가능)
    impossible = [UP, DOWN, DOWN, DOWN, UP, DOWN]
    similar = [UP, DOWN, DOWN, DOWN, DOWN, DOWN]  # CTR만 다른 정상 패턴
    patterns = [make_pattern("T-6", similar)]
    input_directions = dict(zip(REQUIRED_METRICS, impossible))

    result = diagnose(input_directions, patterns)

    assert result["status"] == "no_match"
    assert result["input"] == input_directions


# 필수 지표에 허용되지 않은 값("상승"처럼 "↑ 상승"이 아닌 문자열)이 들어왔을 때 ValueError를 발생시키는지 확인
def test_invalid_direction_value_raises_value_error():
    patterns = [make_pattern("T-7", [DOWN] * 6)]
    input_directions = dict(zip(REQUIRED_METRICS, [DOWN] * 6))
    input_directions["CTR"] = "상승"  # 잘못된 값

    with pytest.raises(ValueError):
        diagnose(input_directions, patterns)


# 패턴표에 조건이 같은 패턴이 2개 있으면 diagnose가 RuntimeError 내는지 확인
def test_duplicate_patterns_raise_runtime_error():
    patterns = [
        make_pattern("T-8", [DOWN] * 6),
        make_pattern("T-9", [DOWN] * 6),
    ]
    input_directions = dict(zip(REQUIRED_METRICS, [DOWN] * 6)) 

    with pytest.raises(RuntimeError):
        diagnose(input_directions, patterns)


# 패턴표를 점검하는 validate_patterns가 정상이면 [] 반환
def test_validate_patterns_returns_empty_for_valid_patterns():
    patterns = [
        make_pattern("V-1", [DOWN] * 6),
        make_pattern("V-2", [UP] * 6, {"도달수": DOWN}),
    ]

    assert validate_patterns(patterns) == []


# 조건 중복일때 테스트
def test_validate_patterns_detects_duplicate_conditions():
    patterns = [
        make_pattern("V-3", [DOWN] * 6),
        make_pattern("V-4", [DOWN] * 6),
    ]

    problems = validate_patterns(patterns)

    assert len(problems) == 1
    assert "V-4" in problems[0]
    assert "V-3" in problems[0]


# 패턴표에서 선택지표 수 값이 실제와 다를 때 validate_patterns가 문제로 잡아내는지 테스트
def test_validate_patterns_detects_selected_count_mismatch():
    broken = make_pattern("V-5", [DOWN] * 6)
    broken["selected_metric_count"] = 3

    problems = validate_patterns([broken])

    assert len(problems) == 1
    assert "V-5" in problems[0]


# 선택지표 불일치/허용 안 된 값 테스트
def test_validate_patterns_detects_invalid_value():
    required_broken = make_pattern("V-6", [DOWN] * 5 + ["UP"])
    optional_broken = make_pattern("V-7", [DOWN] * 6, {"도달수": "UP"})

    problems = validate_patterns([required_broken, optional_broken])

    assert len(problems) == 2
    assert "V-6" in problems[0]
    assert "V-7" in problems[1]


# 엑셀패턴 테스트
# 패턴을 여러 번 요청해도 엑셀 읽기는 한 번만 일어나는지 확인
def test_get_patterns_loads_once(monkeypatch):
    calls = []

    def fake_load_patterns():
        calls.append(1)
        return [{"pattern_id": "T-0001"}]

    monkeypatch.setattr("aid.engine.pattern_engine.load_patterns", fake_load_patterns)
    get_patterns.cache_clear()

    first = get_patterns()
    second = get_patterns()

    assert len(calls) == 1 # 두 번 요청했지만 읽기는 한 번뿐
    assert first is second # 두 번째도 새로 읽은 게 아니라 같은 리스트 객체를 돌려줬다는 확인

    get_patterns.cache_clear()