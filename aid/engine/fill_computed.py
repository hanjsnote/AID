from aid.engine.direction import UP, DOWN
from aid.engine.pattern_engine import REQUIRED_METRICS
from aid.engine.relations import RELATIONS


def infer_missing(relation, directions):
    """관계식 하나에서 빠진 지표 하나의 방향을 추론한다. 확정할 수 없으면 None."""

    result, left, right = relation
    known = {metric: directions.get(metric) for metric in relation}

    # 입력에 없는 지표를 찾는다.
    missing = [m for m, d in known.items() if d not in (UP, DOWN)]

    # 정확히 하나만 빠졌을 때만 추론한다.
    if len(missing) != 1:
        return None

    target = missing[0]
    result_dir, left_dir, right_dir = (known[m] for m in relation)

    if target == result:
        # 곱하는 두 지표가 같은 방향이면 결과도 같은 방향이다.
        if left_dir == right_dir:
            return target, left_dir
    elif target == left:
        # 결과와 right가 반대 방향이면 left는 결과와 같은 방향이다.
        if result_dir != right_dir:
            return target, result_dir
    else:
        # 결과와 left가 반대 방향이면 right는 결과와 같은 방향이다.
        if result_dir != left_dir:
            return target, result_dir

    return None


def fill_computed_metrics(directions):
    """빠진 필수 지표 중 추론 가능한 것을 채워(채워진 방향, 채운 지표 목록)을 반환한다."""

    filled = dict(directions)
    added = []

    changed = True
    while changed:
        changed = False

        for relation in RELATIONS:
            inferred = infer_missing(relation, filled)
            if inferred is None:
                continue

            metric, direction = inferred
            if metric not in REQUIRED_METRICS: 
                continue

            filled[metric] = direction
            added.append(metric)
            changed = True

    return filled, added