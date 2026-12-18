import math
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Literal, Protocol

from aid.engine.direction import DOWN, UP, compute_direction
from aid.engine.metrics import OPTIONAL_METRICS, REQUIRED_METRICS
from aid.report.schema import (
    RAW_METRICS,
    Level,
    PairTable,
    ReportMap,
    Role,
    RowMetricTable,
    SeriesTable,
)

# ReportMap이 가리키는 셀에서 두 기간의 원값을 읽어 단위별 결과로 만들고,
# 그 값으로 지표를 계산해 상승/하락을 정하는 파일.
# 지표가 행인 표(지표마다 행, 기간마다 열)도 읽어 같은 형태로 만든다.
# 전체 행이 없으면 매체 값을 더해 전체를 만들고, 대표 표 값을 검증 표와 대조한다.
# 진단(패턴 조회)은 여기서 하지 않는다.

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

# 미국식 날짜 형식 (월, 일, 연). 앞 숫자를 월로 본다
MDY_PATTERNS = (re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})"),)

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

    for pattern in MDY_PATTERNS:
        match = pattern.fullmatch(text)

        if match:
            month, day, year = map(int, match.groups())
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


def read_row_metric_table(table: RowMetricTable, cells: CellValues) -> list[UnitValues]:
    """지표가 행인 표에서 단위마다 지표별 행의 이전 열·이번 열 값을 읽는다."""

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
            prev={
                metric: to_number(cells.get(table.sheet, table.prev_column, row))
                for metric, row in unit.rows.items()
            },
            curr={
                metric: to_number(cells.get(table.sheet, table.curr_column, row))
                for metric, row in unit.rows.items()
            },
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
    """보고서의 모든 비교 단위를 두 기간 표, 지표가 행인 표, 날짜별 표 순서로 모은다."""

    units = []

    for pair_table in report_map.pair_tables:
        units.extend(read_pair_table(pair_table, cells))

    for row_metric_table in report_map.row_metric_tables:
        units.extend(read_row_metric_table(row_metric_table, cells))

    for series_table in report_map.series_tables:
        units.append(read_series_table(series_table, cells, today))

    return units


# 여기부터는 읽은 원값으로 지표를 계산하고 진단할 수 있는지 판정하는 부분

# 지표 이름은 엔진의 목록을 순서대로 풀어 쓴다 (순서가 바뀌면 테스트가 잡는다)
IMPRESSIONS, CLICKS, CPC, COST, CTR, CPM = REQUIRED_METRICS
REACH, FREQUENCY, CONVERSIONS, CPA, LANDING_VIEWS = OPTIONAL_METRICS

# 진단에 꼭 필요한 원값 (검사하는 순서대로)
REQUIRED_RAW = (("impressions", IMPRESSIONS), ("clicks", CLICKS), ("cost", COST))

# 엔진의 방향 값과 표에 쓰는 방향 코드
DIRECTION_CODES = {UP: "up", DOWN: "down", None: "same"}


@dataclass(frozen=True)
class MetricRow:
    """원값 표의 한 줄. included가 False면 진단 입력에서 뺀 지표다."""

    label: str
    prev: float
    curr: float
    direction: Literal["up", "down", "same"]
    computed: bool
    included: bool


@dataclass(frozen=True)
class UnitMetrics:
    """비교 단위 하나의 지표 표와 패턴엔진에 넣을 방향."""

    name: str
    level: Level
    sheet: str
    table_title: str
    prev_label: str
    curr_label: str
    period_note: str | None
    rows: tuple[MetricRow, ...]
    directions: dict[str, str]
    notices: tuple[str, ...]
    verification: Literal["match", "mismatch", "none"] = "none"


def _metric_row(label: str, prev: float, curr: float, computed: bool = False) -> MetricRow:
    """두 값을 비교해 한 줄을 만든다. 변동이 없으면 진단 입력에서 뺀다."""

    direction = DIRECTION_CODES[compute_direction(curr, prev)]

    return MetricRow(label, prev, curr, direction, computed, direction != "same")


def _required_problem(unit: UnitValues) -> str | None:
    """필수 원값에 문제가 있으면 그 이유를, 없으면 None을 돌려준다."""

    periods = (unit.prev, unit.curr)

    for key, label in REQUIRED_RAW:
        if any(key not in values for values in periods):
            return f"보고서에서 {label}를 찾지 못했어요"

    for key, label in REQUIRED_RAW:
        if any(values[key] is None for values in periods):
            return f"{label} 값을 읽지 못했어요"

    for key, label in REQUIRED_RAW:
        if any(values[key] <= 0 for values in periods):
            return f"{label}가 0 이하인 기간이 있어 CTR·CPC·CPM을 계산할 수 없어요"

    return None


def _required_rows(
    prev: dict[str, float | None], curr: dict[str, float | None]
) -> list[MetricRow]:
    """노출수·클릭수·매체비와 거기서 계산한 CTR·CPC·CPM 줄을 만든다."""

    prev_imp, prev_clicks, prev_cost = (prev[key] for key, _ in REQUIRED_RAW)
    curr_imp, curr_clicks, curr_cost = (curr[key] for key, _ in REQUIRED_RAW)

    return [
        _metric_row(IMPRESSIONS, prev_imp, curr_imp),
        _metric_row(CLICKS, prev_clicks, curr_clicks),
        _metric_row(COST, prev_cost, curr_cost),
        _metric_row(CTR, prev_clicks / prev_imp, curr_clicks / curr_imp, True),
        _metric_row(CPC, prev_cost / prev_clicks, curr_cost / curr_clicks, True),
        _metric_row(
            CPM, prev_cost / prev_imp * 1000, curr_cost / curr_imp * 1000, True
        ),
    ]


def _unchanged_notice(label: str) -> str:
    """변동이 없어 뺀 지표의 안내 문장을 만든다."""

    return f"{label}는 변동이 없어 이 지표를 빼고 진단했어요"


def _optional_raw(
    unit: UnitValues, key: str, label: str, notices: list[str]
) -> tuple[float, float] | None:
    """선택 원값의 (이전, 이번) 값. 쓸 수 없으면 None. 못 읽은 경우는 안내를 남긴다."""

    # 열이 없는 지표는 안내 없이 넘어간다
    if key not in unit.prev or key not in unit.curr:
        return None

    prev, curr = unit.prev[key], unit.curr[key]

    if prev is None or curr is None or prev < 0 or curr < 0:
        notices.append(f"{label} 값을 읽지 못해 이 지표를 빼고 진단했어요")
        return None

    return prev, curr


def _optional_rows(unit: UnitValues) -> tuple[list[MetricRow], list[str]]:
    """선택 지표 줄과, 지표를 뺀 이유 안내를 만든다. 필수 원값이 정상일 때만 부른다."""

    rows = []
    notices = []

    def add(row: MetricRow) -> None:
        """줄을 추가하고, 변동이 없으면 안내를 남긴다."""

        rows.append(row)

        if not row.included:
            notices.append(_unchanged_notice(row.label))

    reach = _optional_raw(unit, "reach", REACH, notices)

    if reach == (0, 0):
        rows.append(_metric_row(REACH, *reach))
        notices.append("도달수가 두 기간 모두 0이라 도달수·빈도를 빼고 진단했어요")
    elif reach:
        prev_reach, curr_reach = reach
        add(_metric_row(REACH, prev_reach, curr_reach))

        if 0 in reach:
            notices.append("빈도는 도달수가 0인 기간이 있어 계산하지 못해 빼고 진단했어요")
        else:
            add(
                _metric_row(
                    FREQUENCY,
                    unit.prev["impressions"] / prev_reach,
                    unit.curr["impressions"] / curr_reach,
                    True,
                )
            )

    conversions = _optional_raw(unit, "conversions", CONVERSIONS, notices)

    if conversions == (0, 0):
        rows.append(_metric_row(CONVERSIONS, *conversions))
        notices.append("전환수가 두 기간 모두 0이라 전환수·CPA를 빼고 진단했어요")
    elif conversions:
        prev_conversions, curr_conversions = conversions
        add(_metric_row(CONVERSIONS, prev_conversions, curr_conversions))

        if 0 in conversions:
            notices.append("CPA는 전환수가 0인 기간이 있어 계산하지 못해 빼고 진단했어요")
        else:
            add(
                _metric_row(
                    CPA,
                    unit.prev["cost"] / prev_conversions,
                    unit.curr["cost"] / curr_conversions,
                    True,
                )
            )

    landing = _optional_raw(unit, "landing_page_views", LANDING_VIEWS, notices)

    if landing:
        add(_metric_row(LANDING_VIEWS, *landing))

    return rows, notices


def evaluate_unit(unit: UnitValues) -> UnitMetrics | UnitSkipped:
    """단위 하나의 지표를 계산하고 방향을 정한다. 진단할 수 없으면 이유를 담아 돌려준다."""

    def skip(reason: str) -> UnitSkipped:
        """이 단위를 진단하지 못한다는 결과를 만든다."""

        return UnitSkipped(
            unit.name, unit.level, unit.sheet, unit.table_title, reason
        )

    problem = _required_problem(unit)

    if problem:
        return skip(problem)

    required = _required_rows(unit.prev, unit.curr)

    for row in required:
        if not row.included:
            return skip(f"{row.label} 변동이 없어 진단할 수 없어요")

    optional, notices = _optional_rows(unit)
    rows = (*required, *optional)

    return UnitMetrics(
        name=unit.name,
        level=unit.level,
        sheet=unit.sheet,
        table_title=unit.table_title,
        prev_label=unit.prev_label,
        curr_label=unit.curr_label,
        period_note=unit.period_note,
        rows=rows,
        directions={
            row.label: UP if row.direction == "up" else DOWN
            for row in rows
            if row.included
        },
        notices=(*unit.notices, *notices),
    )


def evaluate_units(
    units: list[UnitValues | UnitSkipped],
) -> list[UnitMetrics | UnitSkipped]:
    """main 단위만 계산한다. 이미 진단 못함인 단위는 그대로 두고 check 단위는 뺀다."""

    return [
        unit if isinstance(unit, UnitSkipped) else evaluate_unit(unit)
        for unit in units
        if isinstance(unit, UnitSkipped) or unit.role == "main"
    ]


# 여기부터는 매체 합으로 전체를 만들고, 검증 표와 대조하고, 전 과정을 묶는 부분

# 원값 키와 화면에 보여 줄 지표 이름 (도달수는 합치지 않아서 없다)
SUM_LABELS = {
    "impressions": IMPRESSIONS,
    "clicks": CLICKS,
    "cost": COST,
    "conversions": CONVERSIONS,
    "landing_page_views": LANDING_VIEWS,
}

TOTAL_NAME = "전체(매체 합산)"


def add_total(
    units: list[UnitValues | UnitSkipped],
) -> list[UnitValues | UnitSkipped]:
    """보고서에 전체가 없으면 매체 값을 더한 전체 단위를 맨 앞에 넣은 새 목록을 만든다."""

    # check 단위를 뺀 목록. UnitSkipped는 항상 대표 표에서만 나온다
    mains = [
        unit for unit in units if isinstance(unit, UnitSkipped) or unit.role == "main"
    ]

    # 전체가 이미 있거나(진단 못함 포함), 빠진 매체가 있어 합이 모자라면 만들지 않는다
    if any(
        unit.level == "total" or isinstance(unit, UnitSkipped) for unit in mains
    ):
        return list(units)

    # 여기까지 왔으면 mains는 모두 값을 읽은 매체 단위다
    if len(mains) < 2:
        return list(units)

    if len({(unit.prev_label, unit.curr_label) for unit in mains}) != 1:
        return list(units)

    # 모든 매체의 두 기간에 다 있는 지표만 더한다
    metrics = [
        metric
        for metric in RAW_METRICS
        if metric in SUM_LABELS
        and all(metric in unit.prev and metric in unit.curr for unit in mains)
    ]
    found = {key for unit in mains for key in (*unit.prev, *unit.curr)}
    count = len(mains)

    notices = [f"매체 {count}개의 값을 더해 계산했어요"]
    notices.extend(
        f"{SUM_LABELS[metric]}는 일부 매체에만 있어 전체에서는 뺐어요"
        for metric in RAW_METRICS
        if metric in SUM_LABELS and metric in found and metric not in metrics
    )

    if "reach" in found:
        notices.append("도달수는 매체끼리 합칠 수 없어 뺐어요")

    period_notes = {unit.period_note for unit in mains}

    total = UnitValues(
        name=TOTAL_NAME,
        level="total",
        role="main",
        sheet="",
        table_title=f"매체 {count}개 합산",
        prev_label=mains[0].prev_label,
        curr_label=mains[0].curr_label,
        period_note=mains[0].period_note if len(period_notes) == 1 else None,
        prev=_sum_rows([{m: unit.prev[m] for m in metrics} for unit in mains]),
        curr=_sum_rows([{m: unit.curr[m] for m in metrics} for unit in mains]),
        notices=tuple(notices),
    )

    return [total, *units]


def _check_values(unit: UnitValues) -> list[float] | None:
    """대조에 쓰는 노출·클릭·비용의 두 기간 값 6개. 하나라도 없으면 None."""

    values = [
        period.get(metric)
        for period in (unit.prev, unit.curr)
        for metric in ZERO_CHECK_METRICS
    ]

    return None if None in values else values


def verify_unit(
    unit: UnitValues, checks: list[UnitValues]
) -> Literal["match", "mismatch", "none"]:
    """대표 표 단위를 검증 표와 값으로 대조한다.

    검증 표는 머리글이 틀릴 수 있어 이름이 달라도 값이 같으면 일치로 본다.
    """

    values = _check_values(unit)

    if values is not None:
        for check in checks:
            others = _check_values(check)

            if others is not None and all(
                abs(value - other) <= 1 for value, other in zip(values, others)
            ):
                return "match"

    if any(check.name == unit.name for check in checks):
        return "mismatch"

    return "none"


def analyze_units(
    units: list[UnitValues | UnitSkipped],
) -> list[UnitMetrics | UnitSkipped]:
    """전체 만들기, 지표 계산, 검증 대조를 차례로 한다. check 단위는 결과에서 뺀다.

    판정해 보아 진단 못한 단위가 하나라도 있으면 합산 전체는 만들지 않는다
    (그 매체 값이 빠진 채 합산하면 값이 왜곡되기 때문).
    """

    checks = []
    mains = []

    candidates = [
        unit for unit in units if isinstance(unit, UnitSkipped) or unit.role == "main"
    ]
    has_undiagnosable = any(
        isinstance(result, UnitSkipped) for result in evaluate_units(candidates)
    )
    with_total = list(units) if has_undiagnosable else add_total(units)

    for unit in with_total:
        if isinstance(unit, UnitValues) and unit.role == "check":
            checks.append(unit)
        else:
            mains.append(unit)

    # evaluate_units는 main 목록을 순서대로 하나씩 바꾸므로 위치로 짝이 맞는다
    return [
        replace(result, verification=verify_unit(unit, checks))
        if isinstance(result, UnitMetrics)
        else result
        for unit, result in zip(mains, evaluate_units(mains))
    ]


def analyze_report(
    report_map: ReportMap, cells: CellValues, today: date
) -> list[UnitMetrics | UnitSkipped]:
    """보고서 셀을 읽어 단위별 지표 결과까지 한 번에 만든다."""

    return analyze_units(read_units(report_map, cells, today))
