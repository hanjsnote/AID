import sys
import time

from aid.engine.pattern_engine import (
    OPTIONAL_METRICS,
    REQUIRED_METRICS,
    find_patterns,
    load_patterns,
)

TEST_INPUT = {
    "노출수": "↓ 하락",
    "클릭수": "↓ 하락",
    "CPC": "↓ 하락",
    "매체비": "↓ 하락",
    "CTR": "↓ 하락",
    "CPM": "↓ 하락",
}


def measure(func, repeat):
    """func를 repeat번 실행해서 1회당 평균 시간(ms)을 돌려준다."""
    start = time.perf_counter()
    for _ in range(repeat):
        func()
    elapsed = time.perf_counter() - start
    return elapsed / repeat * 1000


def build_key(required, optional, copy_no=0):
    """필수 6개 + 선택 5개 방향 + 복사본 번호를 하나의 키(튜플)로 만든다."""
    return (
        copy_no,
        tuple(required[m] for m in REQUIRED_METRICS),
        tuple(optional[m] for m in OPTIONAL_METRICS),
    )


def build_index(patterns, copies=1):
    """패턴 목록으로 딕셔너리 인덱스를 만든다.

    copies가 2 이상이면 복사본마다 번호를 붙여 키를 유일하게 만든다.
    같은 복사본 안에서 키가 중복되면 에러를 낸다.
    """
    index = {}
    for copy_no in range(copies):
        for p in patterns:
            key = build_key(
                p["required_directions"], p["optional_directions"], copy_no
            )
            if key in index:
                raise ValueError(f"중복된 패턴 키: {p['pattern_id']}")
            index[key] = p
    return index


def find_by_index(input_directions, index):
    """입력 방향으로 인덱스에서 패턴 1개를 바로 찾는다 (0번 복사본 기준)."""
    optional = {m: input_directions.get(m, "미포함") for m in OPTIONAL_METRICS}
    key = build_key(input_directions, optional, copy_no=0)
    return index.get(key)


def verify_all(patterns, index):
    """모든 패턴을 입력으로 넣어 두 방식의 결과가 같은지 확인한다."""
    for p in patterns:
        input_directions = {
            **p["required_directions"],
            **{m: d for m, d in p["optional_directions"].items() if d != "미포함"},
        }
        by_loop = find_patterns(input_directions, patterns)
        by_index = find_by_index(input_directions, index)

        assert len(by_loop) == 1, f"{p['pattern_id']}: 반복문 결과 {len(by_loop)}개"
        assert by_index is not None, f"{p['pattern_id']}: 인덱스 조회 실패"
        assert by_loop[0]["pattern_id"] == by_index["pattern_id"] == p["pattern_id"]

    print(f"전수 검증 통과: {len(patterns)}개")


def run_benchmark(patterns):
    """규모를 키워가며 O(n), O(1) 조회 시간과 인덱스 구축 시간을 잰다."""
    results = []

    for multiplier in (1, 10, 100):
        scaled = patterns * multiplier

        # 1) 인덱스 구축 시간 (1회 측정)
        start = time.perf_counter()
        index = build_index(patterns, copies=multiplier)
        build_ms = (time.perf_counter() - start) * 1000

        # 2) O(n) 조회: 데이터가 클수록 느리므로 반복 횟수를 줄인다
        loop_ms = measure(
            lambda: find_patterns(TEST_INPUT, scaled), 1000 // multiplier
        )

        # 3) O(1) 조회: 매우 빨라서 많이 반복한다
        index_ms = measure(lambda: find_by_index(TEST_INPUT, index), 100000)

        results.append((len(scaled), loop_ms, index_ms, build_ms))

    return results


def print_table(results):
    print(
        f"{'패턴 수':>9} | {'O(n) 조회(ms)':>13} | {'O(1) 조회(ms)':>13} | "
        f"{'배율':>9} | {'구축(ms)':>9} | {'손익분기(회)':>11}"
    )
    print("-" * 82)
    for count, loop_ms, index_ms, build_ms in results:
        speedup = loop_ms / index_ms
        # 구축 비용 / (조회 1회당 절약 시간) = 몇 번 조회하면 본전인가
        break_even = build_ms / (loop_ms - index_ms)
        print(
            f"{count:>9} | {loop_ms:>13.3f} | {index_ms:>13.6f} | "
            f"{speedup:>8.0f}x | {build_ms:>9.1f} | {break_even:>11.1f}"
        )


def main():
    patterns = load_patterns()

    if "--verify" in sys.argv:
        verify_all(patterns, build_index(patterns))

    results = run_benchmark(patterns)
    print_table(results)


if __name__ == "__main__":
    main()