from aid.engine.direction import UP, DOWN

# (결과, 곱하는 지표 1, 곱하는 지표 2): 결과 = 곱1 × 곱2
# CPM의 ×1000 같은 상수배는 방향에 영향이 없어 생략한다.
RELATIONS = [
    ("클릭수", "CTR", "노출수"),
    ("매체비", "CPC", "클릭수"),
    ("매체비", "CPM", "노출수"),
    ("CPM", "CPC", "CTR"),
    ("매체비", "CPA", "전환수"),
    ("노출수", "도달수", "빈도"),
]


def find_contradictions(directions):
    """지표 방향이 곱셈 관계에 어긋나는 조합을 찾아 문제 목록으로 반환한다. 정상이면 빈 리스트."""

    problems = []

    for result, left, right in RELATIONS:
        result_dir = directions.get(result)
        left_dir = directions.get(left)
        right_dir = directions.get(right)

        # 세 지표가 모두 상승/하락으로 있을 때만 검사한다.
        if any(d not in (UP, DOWN) for d in (result_dir, left_dir, right_dir)):
            continue

        # 곱하는 두 지표가 같은 방향인데 결과가 다르면 모순이다.
        if left_dir == right_dir and result_dir != left_dir:
            problems.append(
                f"{result} = {left} × {right}: "
                f"{result} {result_dir}, {left} {left_dir}, {right} {right_dir}"
            )

    return problems