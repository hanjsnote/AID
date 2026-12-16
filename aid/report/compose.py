from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from aid.engine.pattern_engine import diagnose
from aid.report.compute import UnitMetrics, UnitSkipped
from aid.report.schema import ReportMap

# 보고서 결과 카드의 원값 표에 보여 줄 숫자 문자열을 만드는 파일.
# 지표마다 표시 방식(자릿수, 퍼센트)을 정하고, 반올림하면 같아 보이는 값은 자릿수를 늘려 구분한다.
# 또한 단위마다 패턴엔진으로 진단해 결과를 나누고,
# GPT 기억용 짧은 요약 텍스트(단위·패턴 ID·진단 유형·지표 방향)를 만든다.

# 리워드형 보고서 요약·카드에 붙이는 안내 문구
REWARD_NOTICE = "지표에 따른 분석 결과이며, 리워드 요소는 반영하지 않았습니다."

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


def build_summary(
    file_name: str,
    report_map: ReportMap,
    results: Sequence[UnitResult],
    skipped: Sequence[UnitSkipped],
) -> str:
    """GPT 기억용 요약 텍스트를 만든다 (단위·패턴 ID·진단 유형·지표 방향만, 인사이트 등은 넣지 않음)."""

    periods = {(r.metrics.prev_label, r.metrics.curr_label) for r in results}
    same_period = len(periods) == 1

    def suffix(metrics: UnitMetrics) -> str:
        if same_period:
            return ""
        return f" ({metrics.prev_label} vs {metrics.curr_label})"

    lines = [f"[보고서 분석 결과] {file_name}"]

    if same_period:
        prev_label, curr_label = next(iter(periods))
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
