import sys
import time
from itertools import product

REQ_VALUES = ("↑ 상승", "↓ 하락")
OPT_VALUES = ("↑ 상승", "↓ 하락", "미포함")

LEVELS = [(6, 5), (7, 6), (8, 7), (9, 8), (10, 9)]


def measure(func, repeat):
    """func를 repeat번 실행해서 1회당 평균 시간(ms)을 돌려준다."""
    start = time.perf_counter()
    for _ in range(repeat):
        func()
    return (time.perf_counter() - start) / repeat * 1000


def run_level(req_n, opt_n):
    """필수 req_n개 + 선택 opt_n개의 모든 조합을 만들어 조회 시간을 잰다."""
    req_list = list(product(REQ_VALUES, repeat=req_n))
    opt_list = list(product(OPT_VALUES, repeat=opt_n))
    patterns = [(r, o) for r in req_list for o in opt_list]

    # 조회할 입력: 필수 전부 하락 + 선택 전부 미포함
    target = (("↓ 하락",) * req_n, ("미포함",) * opt_n)

    # 인덱스 구축 시간
    start = time.perf_counter()
    index = {p: i for i, p in enumerate(patterns)}
    build_ms = (time.perf_counter() - start) * 1000

    # 정확성 확인: 두 방식이 같은 패턴 1개를 찾는다
    found = [p for p in patterns if p == target]
    assert len(found) == 1 and patterns[index[target]] == target

    repeat = max(1, 2_000_000 // len(patterns))
    loop_ms = measure(lambda: [p for p in patterns if p == target], repeat)
    index_ms = measure(lambda: index.get(target), 100000)

    return len(patterns), loop_ms, index_ms, build_ms


def main():
    levels = LEVELS + ([(10, 9)] if "--full" in sys.argv else [])

    print(
        f"{'필수+선택':>9} | {'패턴 수':>10} | {'O(n)(ms)':>10} | "
        f"{'O(1)(ms)':>10} | {'구축(ms)':>10}"
    )
    print("-" * 62)

    for req_n, opt_n in levels:
        count, loop_ms, index_ms, build_ms = run_level(req_n, opt_n)
        print(
            f"{req_n:>4}+{opt_n:<4} | {count:>10} | {loop_ms:>10.2f} | "
            f"{index_ms:>10.6f} | {build_ms:>10.1f}",
            flush=True,
        )


if __name__ == "__main__":
    main()