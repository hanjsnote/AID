import copy

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from aid.engine.chat_flow import NO_MATCH_MESSAGE
from aid.engine.pattern_engine import diagnose
from aid.report.compute import UnitMetrics, UnitSkipped
from aid.report.schema import ReportMap

# 보고서 결과 카드의 원값 표에 보여 줄 숫자 문자열을 만드는 파일.
# 지표마다 표시 방식(자릿수, 퍼센트)을 정하고, 반올림하면 같아 보이는 값은 자릿수를 늘려 구분한다.
# 또한 단위마다 패턴엔진으로 진단해 결과를 나누고,
# GPT 기억용 짧은 요약 텍스트(단위·패턴 ID·진단 유형·지표 방향)를 만들고,
# 화면에 보여 주고 저장할 카드 JSON(payload)을 조립한다.
# 매칭된 매체 카드가 있으면 전체 카드는 참고용이라 실행 목록에 추가할 수 없다(recordable_flags).
# 응답을 만들 때는 카드마다 "실행 목록에 있음(recorded)" 상태를 복사본에 붙인다(with_recorded).

# 리워드형 보고서 요약·카드에 붙이는 안내 문구
REWARD_NOTICE = "지표에 따른 분석 결과이며, 리워드 요소는 반영하지 않았습니다."

# 참고용 전체 카드에 붙이는 안내 문구
REFERENCE_NOTICE = "매체별 값을 합산한 참고용 진단이라 실행 목록에 추가할 수 없어요. 효과 확인은 매체 카드에서 해 주세요."

# 값이 없을 때 보여 줄 글자
NO_VALUE = "-"

# 기본 자릿수에서 최대 몇 자리까지 늘려 볼지
EXTRA_DIGITS_LIMIT = 4

# 지표별 (기본 소수 자릿수, 곱할 수, 끝에 붙일 글자). CTR은 비율로 저장되어 100을 곱한다.
_STYLES = {
    "노출수": (0, 1, ""),
    "클릭수": (0, 1, ""),
    "전환수": (0, 1, ""),
    "도달수": (0, 1, ""),
    "랜딩페이지 조회수": (0, 1, ""),
    "매체비": (0, 1, ""),
    "CPC": (0, 1, ""),
    "CPM": (0, 1, ""),
    "CPA": (0, 1, ""),
    "CTR": (2, 100, "%"),
    "빈도": (2, 1, ""),
}


def _format_value(
    value: float | int | None, digits: int, scale: int, suffix: str
) -> str:
    """값 하나를 정해진 자릿수의 문자열로 만든다. 값이 없으면 "-"."""

    if value is None:
        return NO_VALUE

    return f"{value * scale:,.{digits}f}{suffix}"


def format_row_values(
    label: str,
    prev: float | int | None,
    curr: float | int | None,
    direction: str,
) -> tuple[str, str]:
    """지표 한 줄의 이전·이번 값을 화면에 보여 줄 문자열로 만든다.

    방향이 up/down인데 반올림하면 두 값이 같아 보이면,
    달라질 때까지(기본 자릿수 + 4자리까지) 두 값의 자릿수를 함께 늘린다.
    """

    if label not in _STYLES:
        raise ValueError(f"모르는 지표예요: {label}")

    base, scale, suffix = _STYLES[label]
    digits = base
    prev_text = _format_value(prev, digits, scale, suffix)
    curr_text = _format_value(curr, digits, scale, suffix)

    can_expand = direction in ("up", "down") and prev is not None and curr is not None

    while can_expand and prev_text == curr_text and digits < base + EXTRA_DIGITS_LIMIT:
        digits += 1
        prev_text = _format_value(prev, digits, scale, suffix)
        curr_text = _format_value(curr, digits, scale, suffix)

    return prev_text, curr_text


@dataclass(frozen=True)
class UnitResult:
    """진단한 단위 하나의 결과. matched면 패턴 1건, no_match면 pattern은 None."""

    metrics: UnitMetrics
    status: Literal["matched", "no_match"]
    pattern: dict | None


def diagnose_units(
    units: Sequence[UnitMetrics | UnitSkipped], patterns
) -> tuple[list[UnitResult], list[UnitSkipped]]:
    """단위마다 패턴엔진으로 진단해, 진단한 결과와 진단하지 못한 단위로 나눈다.

    두 목록 모두 입력 순서를 지킨다. 필수 지표가 빠진 단위가 있으면 ValueError.
    """

    results: list[UnitResult] = []
    skipped: list[UnitSkipped] = []

    for unit in units:
        if isinstance(unit, UnitSkipped):
            skipped.append(unit)
            continue

        diagnosis = diagnose(unit.directions, patterns)

        if diagnosis["status"] == "insufficient":
            raise ValueError(f"필수 지표가 빠진 단위예요: {unit.name}")

        if diagnosis["status"] == "matched":
            results.append(UnitResult(unit, "matched", diagnosis["pattern"]))
        else:
            results.append(UnitResult(unit, "no_match", None))

    return results, skipped


def _direction_line(metrics: UnitMetrics) -> str:
    """진단에 쓴 지표(included)의 방향을 "노출수 상승, CPC 하락" 꼴 한 줄(앞 공백 2칸)로 만든다."""

    words = {"up": "상승", "down": "하락"}
    parts = [
        f"{row.label} {words[row.direction]}"
        for row in metrics.rows
        if row.included and row.direction in words
    ]
    return "  " + ", ".join(parts)


def _common_period(results: Sequence[UnitResult]) -> tuple[str, str] | None:
    """모든 결과의 비교 기간이 같으면 (이전 라벨, 이번 라벨)을, 다르거나 결과가 없으면 None을 돌려준다."""

    periods = {(r.metrics.prev_label, r.metrics.curr_label) for r in results}

    if len(periods) != 1:
        return None

    return next(iter(periods))


def build_summary(
    file_name: str,
    report_map: ReportMap,
    results: Sequence[UnitResult],
    skipped: Sequence[UnitSkipped],
) -> str:
    """GPT 기억용 요약 텍스트를 만든다 (단위·패턴 ID·진단 유형·지표 방향만, 인사이트 등은 넣지 않음)."""

    common = _common_period(results)
    same_period = common is not None

    def suffix(metrics: UnitMetrics) -> str:
        if same_period:
            return ""
        return f" ({metrics.prev_label} vs {metrics.curr_label})"

    lines = [f"[보고서 분석 결과] {file_name}"]

    if same_period:
        prev_label, curr_label = common
        lines.append(f"비교 기간: {prev_label} vs {curr_label}")

    matched = [r for r in results if r.status == "matched"]
    no_match = [r for r in results if r.status == "no_match"]

    if matched:
        lines.append(f"패턴 진단 {len(matched)}건")
        for r in matched:
            lines.append(
                f"- {r.metrics.name}: 패턴 {r.pattern['pattern_id']}"
                f" · {r.pattern['diagnosis']}{suffix(r.metrics)}"
            )
            lines.append(_direction_line(r.metrics))

    if no_match:
        lines.append(f"패턴표에 없는 조합 {len(no_match)}건")
        for r in no_match:
            lines.append(f"- {r.metrics.name}{suffix(r.metrics)}")
            lines.append(_direction_line(r.metrics))

    if skipped:
        lines.append(f"진단하지 못함 {len(skipped)}건")
        for s in skipped:
            lines.append(f"- {s.name}: {s.reason}")

    if report_map.report_type == "reward":
        lines.append(f"안내: {REWARD_NOTICE}")

    return "\n".join(lines)


def recordable_flags(results: Sequence[UnitResult]) -> list[bool]:
    """결과마다 실행 목록(진단 기록)에 추가할 수 있는지를 같은 순서·길이로 돌려준다.

    매칭된 매체 단위가 하나라도 있으면 전체 카드는 매체 값을 합산한 참고용이라 False.
    패턴이 없는 결과도 False. 그 밖의 매칭 결과는 True.
    """

    has_media_match = any(
        r.status == "matched" and r.metrics.level == "media" for r in results
    )

    return [
        r.status == "matched" and not (r.metrics.level == "total" and has_media_match)
        for r in results
    ]


def _check_diagnosis_ids(
    results: Sequence[UnitResult], diagnosis_ids: Sequence[int | None]
) -> None:
    """진단 번호 목록이 결과와 맞는지 검사한다 (개수, 추가 가능한 카드는 정수, 아닌 카드는 None)."""

    if len(diagnosis_ids) != len(results):
        raise ValueError("진단 번호 개수가 결과 개수와 달라요")

    for flag, diagnosis_id in zip(recordable_flags(results), diagnosis_ids):
        if flag:
            ok = isinstance(diagnosis_id, int) and not isinstance(diagnosis_id, bool)
        else:
            ok = diagnosis_id is None

        if not ok:
            raise ValueError("진단 번호가 진단 상태와 맞지 않아요")


def _evidence_text(metrics: UnitMetrics) -> str:
    """카드 아래에 보여 줄 근거 문장을 출처와 검증 결과에 맞게 만든다."""

    if metrics.sheet == "":
        source = metrics.table_title
    else:
        source = f"{metrics.sheet} 시트 · {metrics.table_title}"

    if metrics.verification == "match":
        return f"근거: {source} · 검증 표와 값이 같아요 ✓"

    if metrics.verification == "mismatch":
        return f"근거: {source} · 검증 표와 값이 달라요. 원본을 확인해 주세요"

    return f"근거: {source}"


def _build_card(result: UnitResult, diagnosis_id: int | None, recordable: bool) -> dict:
    """진단 결과 한 건을 화면에 보여 줄 카드 dict로 만든다. 참고용 카드에는 안내 문구를 맨 끝에 붙인다."""

    metrics = result.metrics
    pattern = result.pattern
    matched = result.status == "matched"

    notices = list(metrics.notices)
    if matched and not recordable:
        notices.append(REFERENCE_NOTICE)

    rows = []
    for row in metrics.rows:
        prev_text, curr_text = format_row_values(
            row.label, row.prev, row.curr, row.direction
        )
        rows.append(
            {
                "label": row.label,
                "prev": row.prev,
                "curr": row.curr,
                "prevText": prev_text,
                "currText": curr_text,
                "direction": row.direction,
                "computed": row.computed,
                "included": row.included,
            }
        )

    return {
        "kind": "diagnosed" if matched else "noMatch",
        "unitName": metrics.name,
        "level": metrics.level,
        "diagnosisId": diagnosis_id,
        "recordable": recordable,
        "patternId": pattern["pattern_id"] if matched else None,
        "pattern": (
            {
                "diagnosisType": pattern["diagnosis"],
                "insight": pattern["insight"],
                "recommendedAction": pattern["recommended_action"],
                "validationMetric": pattern["validation_metric"],
            }
            if matched
            else None
        ),
        "message": None if matched else NO_MATCH_MESSAGE,
        "prevLabel": metrics.prev_label,
        "currLabel": metrics.curr_label,
        "periodNote": metrics.period_note,
        "rows": rows,
        "notices": notices,
        "evidence": {
            "text": _evidence_text(metrics),
            "verification": metrics.verification,
        },
    }


def build_payload(
    file_name: str,
    report_map: ReportMap,
    results: Sequence[UnitResult],
    skipped: Sequence[UnitSkipped],
    diagnosis_ids: Sequence[int | None],
) -> dict:
    """보고서 분석 결과 카드 전체 JSON(payload)을 만든다.

    진단 번호는 결과와 같은 순서로 짝지은 뒤, "total" 단위 카드를 맨 앞으로 옮긴다.
    매칭된 매체가 있으면 전체 카드는 참고용이라 번호가 None이고 recordable이 False다.
    번호 목록이 결과와 맞지 않으면 ValueError.
    """

    _check_diagnosis_ids(results, diagnosis_ids)

    flags = recordable_flags(results)
    cards = [_build_card(r, i, f) for r, i, f in zip(results, diagnosis_ids, flags)]
    # 정렬은 순서를 지키므로 total이 아닌 카드끼리는 원래 순서가 유지된다
    cards.sort(key=lambda card: card["level"] != "total")

    common = _common_period(results)
    diagnosed = sum(1 for r in results if r.status == "matched")

    return {
        "version": 1,
        "fileName": file_name,
        "reportTitle": report_map.report_title,
        "reportType": report_map.report_type,
        "period": f"{common[0]} vs {common[1]}" if common else None,
        "notices": [REWARD_NOTICE] if report_map.report_type == "reward" else [],
        "counts": {
            "diagnosed": diagnosed,
            "noMatch": len(results) - diagnosed,
            "skipped": len(skipped),
        },
        "cards": cards,
        "skipped": [
            {"unitName": s.name, "level": s.level, "reason": s.reason} for s in skipped
        ],
    }


def with_recorded(payload: dict, recorded_ids: set[int]) -> dict:
    """응답용으로 카드마다 "실행 목록에 있음"(recorded) 상태를 붙인 복사본을 돌려준다.

    DB에 저장한 payload는 바꾸지 않고, 응답용 복사본에만 recorded를 붙인다.
    카드의 진단 번호가 있고 recorded_ids에 들어 있으면 True, 아니면 False.
    """

    result = copy.deepcopy(payload)

    for card in result["cards"]:
        diagnosis_id = card["diagnosisId"]
        card["recorded"] = diagnosis_id is not None and diagnosis_id in recorded_ids

    return result
