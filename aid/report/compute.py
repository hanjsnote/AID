import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from aid.report.schema import Level, PairTable, ReportMap, Role, SeriesTable

# ReportMap이 가리키는 셀에서 두 기간의 원값을 읽어 단위별 결과로 만드는 파일.
# 지표 계산(CTR 등), 상승/하락 판정, 진단은 여기서 하지 않는다.

# 이 지표들이 모두 0인 행은 "0인 행"(끝에 있으면 마감 전)으로 본다
ZERO_CHECK_METRICS = ("impressions", "clicks", "cost")

TOTAL_WORDS = ("합계", "총계", "total")

DEFAULT_PREV_LABEL = "이전 기간"
DEFAULT_CURR_LABEL = "이번 기간"

REACH_NOTICE = "도달수는 날짜별로 합칠 수 없어 제외했어요"

# 연도가 있는 날짜 형식 (연, 월, 일)
YEAR_PATTERNS = (
    re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})"),
    re.compile(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?"),
    re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})"),
    re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일"),
)

# 연도가 없는 날짜 형식 (월, 일)
NO_YEAR_PATTERNS = (
    re.compile(r"(\d{1,2})/(\d{1,2})"),
    re.compile(r"(\d{1,2})\.(\d{1,2})"),
    re.compile(r"(\d{1,2})-(\d{1,2})"),
    re.compile(r"(\d{1,2})월\s*(\d{1,2})일"),
)


class CellValues(Protocol):
    """셀 값을 꺼내 주는 객체의 모양."""

    def get(self, sheet: str, column: str, row: int) -> object:
        """시트·열·행의 값을 돌려준다. 빈 칸은 None."""
        ...


@dataclass(frozen=True)
class UnitValues:
    """비교 단위 하나의 이전 기간·이번 기간 원값. 값이 None이면 읽기 실패."""

    name: str
    level: Level
    role: Role
    sheet: str
    table_title: str
    prev_label: str
    curr_label: str
    period_note: str | None
    prev: dict[str, float | None]
    curr: dict[str, float | None]
    notices: tuple[str, ...]


@dataclass(frozen=True)
class UnitSkipped:
    """비교할 값을 만들지 못한 단위와 그 이유."""

    name: str
    level: Level
    sheet: str
    table_title: str
    reason: str


def to_number(value: object) -> float | None:
    """셀 값을 실수로 바꾼다. 빈 칸과 "-"는 0, 읽을 수 없으면 None."""

    # True/False는 파이썬에서 int로 취급되므로 먼저 거른다
    if isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        return float(value)

    if value is None:
        return 0.0

    if not isinstance(value, str):
        return None

    text = value.strip()

    if text in ("", "-"):
        return 0.0

    try:
        number = float(re.sub(r"[,₩원\s]", "", text))
    except ValueError:
        return None

    # "nan", "inf" 같은 글자는 숫자로 치지 않는다
    return number if math.isfinite(number) else None


def _make_date(year: int, month: int, day: int) -> date | None:
    """날짜를 만든다. 달력에 없는 날짜면 None."""

    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_date_text(text: str, today: date) -> date | None:
    """날짜를 적은 글자를 날짜로 바꾼다. 읽을 수 없으면 None."""

    # "12/01(화)"처럼 괄호에 적힌 요일은 지운다
    text = re.sub(r"\([^)]*\)", "", text).strip()

    for pattern in YEAR_PATTERNS:
        match = pattern.fullmatch(text)

        if match:
            year, month, day = map(int, match.groups())
            return _make_date(year, month, day)

    for pattern in NO_YEAR_PATTERNS:
        match = pattern.fullmatch(text)

        if match:
            month, day = map(int, match.groups())
            # 오늘보다 뒤의 월·일이면 작년 날짜로 본다
            is_future = (month, day) > (today.month, today.day)
            return _make_date(today.year - 1 if is_future else today.year, month, day)

    return None


def parse_dates(values: list[object], today: date) -> list[date | None]:
    """날짜 칸 값들을 날짜로 바꾼다. 날짜가 아닌 칸은 None.

    연도 없는 날짜는 오늘을 넘지 않는 가장 가까운 연도로 정한다.
    1년 넘게 지난 보고서는 연도가 틀릴 수 있음.
    """

    dates = []

    for value in values:
        # datetime은 date의 한 종류라서 먼저 검사한다
        if isinstance(value, datetime):
            dates.append(value.date())
        elif isinstance(value, date):
            dates.append(value)
        elif isinstance(value, str):
            dates.append(_parse_date_text(value, today))
        else:
            dates.append(None)

    return dates


def _read_metrics(
    cells: CellValues, sheet: str, columns: dict[str, str], row: int
) -> dict[str, float | None]:
    """한 행에서 열이 지정된 지표들의 값을 읽는다."""

    return {
        metric: to_number(cells.get(sheet, column, row))
        for metric, column in columns.items()
    }


def read_pair_table(table: PairTable, cells: CellValues) -> list[UnitValues]:
    """두 기간 표에서 단위마다 이전 행과 이번 행의 값을 읽는다."""

    return [
        UnitValues(
            name=unit.name,
            level=unit.level,
            role=table.role,
            sheet=table.sheet,
            table_title=table.title,
            prev_label=table.prev_label or DEFAULT_PREV_LABEL,
            curr_label=table.curr_label or DEFAULT_CURR_LABEL,
            period_note=None,
            prev=_read_metrics(cells, table.sheet, table.prev_columns, unit.prev_row),
            curr=_read_metrics(cells, table.sheet, table.curr_columns, unit.curr_row),
            notices=(),
        )
        for unit in table.units
    ]


def _is_zero_row(values: dict[str, float | None]) -> bool:
    """노출·클릭·비용(있는 것만)이 모두 0인 행인지 확인한다."""

    checked = [values[metric] for metric in ZERO_CHECK_METRICS if metric in values]

    return bool(checked) and all(value == 0.0 for value in checked)


def _trim_trailing_zero_rows(rows: list[tuple]) -> list[tuple]:
    """(날짜 또는 라벨, 값) 행 목록에서 맨 끝에 이어지는 0인 행을 잘라낸다."""

    end = len(rows)

    while end > 0 and _is_zero_row(rows[end - 1][1]):
        end -= 1

    return rows[:end]


def _sum_rows(rows: list[dict[str, float | None]]) -> dict[str, float | None]:
    """행들을 지표별로 더한다. 읽기 실패가 하나라도 있는 지표는 None."""

    totals = {}

    for metric in rows[0]:
        values = [row[metric] for row in rows]
        totals[metric] = None if None in values else sum(values)

    return totals


def _skipped(table: SeriesTable, reason: str) -> UnitSkipped:
    """날짜별 표를 비교하지 못했다는 결과를 만든다."""

    return UnitSkipped(
        name=table.unit_name,
        level=table.level,
        sheet=table.sheet,
        table_title=table.title,
        reason=reason,
    )


def _series_values(
    table: SeriesTable,
    prev_label: str,
    curr_label: str,
    period_note: str | None,
    prev: dict[str, float | None],
    curr: dict[str, float | None],
    notices: tuple[str, ...] = (),
) -> UnitValues:
    """날짜별 표의 비교 결과를 만든다. 역할은 항상 "main"이다."""

    return UnitValues(
        name=table.unit_name,
        level=table.level,
        role="main",
        sheet=table.sheet,
        table_title=table.title,
        prev_label=prev_label,
        curr_label=curr_label,
        period_note=period_note,
        prev=prev,
        curr=curr,
        notices=notices,
    )


def _short(day: date) -> str:
    """날짜를 "MM/DD"로 적는다."""

    return f"{day:%m/%d}"


def _read_day_series(
    table: SeriesTable, cells: CellValues, today: date
) -> UnitValues | UnitSkipped:
    """일별 표를 월~일 주로 합산해 마지막 완전한 주와 바로 앞 주를 비교한다."""

    columns = dict(table.columns)
    notices = ()

    # 도달수는 서로 다른 사람 수라 날짜끼리 더하면 부풀려진다
    if columns.pop("reach", None) is not None:
        notices = (REACH_NOTICE,)

    row_numbers = range(table.first_row, table.last_row + 1)
    days = parse_dates(
        [cells.get(table.sheet, table.date_column, row) for row in row_numbers],
        today,
    )
    rows = [
        (day, _read_metrics(cells, table.sheet, columns, row))
        for day, row in zip(days, row_numbers)
        if day is not None
    ]

    if not rows:
        return _skipped(table, "날짜를 읽지 못했어요")

    if len({day for day, _ in rows}) != len(rows):
        return _skipped(table, "같은 날짜가 여러 번 있어요")

    rows.sort(key=lambda item: item[0])
    first_day, last_day = rows[0][0], rows[-1][0]

    weeks = {}

    for day, values in _trim_trailing_zero_rows(rows):
        monday = day - timedelta(days=day.weekday())
        weeks.setdefault(monday, []).append(values)

    full_weeks = {monday for monday, week in weeks.items() if len(week) == 7}
    curr_monday = max(full_weeks, default=None)

    if curr_monday is None or curr_monday - timedelta(days=7) not in full_weeks:
        return _skipped(table, "비교할 수 있는 연속된 완전한 주가 2개보다 적어요")

    prev_monday = curr_monday - timedelta(days=7)
    prev_label, curr_label = (
        f"{_short(monday)}~{_short(monday + timedelta(days=6))}"
        for monday in (prev_monday, curr_monday)
    )
    period_note = (
        f"전체 기간 {_short(first_day)}~{_short(last_day)} 중 "
        f"{prev_label} vs {curr_label} 비교(월~일 주 단위 합산)"
    )

    return _series_values(
        table,
        prev_label,
        curr_label,
        period_note,
        _sum_rows(weeks[prev_monday]),
        _sum_rows(weeks[curr_monday]),
        notices,
    )


def _period_label(value: object, granularity: str) -> str:
    """주·월 표의 날짜 칸 값을 화면에 보여 줄 라벨로 바꾼다."""

    if isinstance(value, date):
        return _short(value) if granularity == "week" else f"{value:%Y/%m}"

    return str(value).strip()


def _read_period_series(
    table: SeriesTable, cells: CellValues
) -> UnitValues | UnitSkipped:
    """주·월 단위 표에서 행 순서로 마지막 두 행을 비교한다."""

    rows = []

    for row in range(table.first_row, table.last_row + 1):
        value = cells.get(table.sheet, table.date_column, row)
        text = "" if value is None else str(value).strip().lower()

        if not text or any(word in text for word in TOTAL_WORDS):
            continue

        rows.append((value, _read_metrics(cells, table.sheet, table.columns, row)))

    rows = _trim_trailing_zero_rows(rows)

    if len(rows) < 2:
        return _skipped(table, "비교할 기간이 2개보다 적어요")

    (prev_value, prev), (curr_value, curr) = rows[-2:]

    return _series_values(
        table,
        _period_label(prev_value, table.granularity),
        _period_label(curr_value, table.granularity),
        None,
        prev,
        curr,
    )


def read_series_table(
    table: SeriesTable, cells: CellValues, today: date
) -> UnitValues | UnitSkipped:
    """날짜별 표 하나에서 비교할 두 기간의 값을 만든다."""

    if table.granularity == "day":
        return _read_day_series(table, cells, today)

    return _read_period_series(table, cells)


def read_units(
    report_map: ReportMap, cells: CellValues, today: date
) -> list[UnitValues | UnitSkipped]:
    """보고서의 모든 비교 단위를 두 기간 표, 날짜별 표 순서로 모은다."""

    units = []

    for pair_table in report_map.pair_tables:
        units.extend(read_pair_table(pair_table, cells))

    for series_table in report_map.series_tables:
        units.append(read_series_table(series_table, cells, today))

    return units
