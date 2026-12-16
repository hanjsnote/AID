
# 보고서 결과 카드의 원값 표에 보여 줄 숫자 문자열을 만드는 파일.
# 지표마다 표시 방식(자릿수, 퍼센트)을 정하고, 반올림하면 같아 보이는 값은 자릿수를 늘려 구분한다.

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
