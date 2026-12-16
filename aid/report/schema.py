import re
from dataclasses import dataclass, fields
from typing import Literal, get_args

# LLM이 엑셀 보고서 구조를 해석한 결과(ReportMap)의 모양을 정하는 파일.
# 결과에는 숫자 값 없이 "어느 시트·행·열에 무엇이 있는지"만 담긴다.
# dataclass, OpenAI strict 모드용 JSON 스키마, dict를 검사해 바꾸는 함수가 있다.

RawMetric = Literal[
    "impressions", "clicks", "cost", "conversions", "reach", "landing_page_views"
]
ReportType = Literal["performance", "reward", "sns", "unknown"]
Role = Literal["main", "check"]
CostVat = Literal["included", "excluded", "unknown"]
Level = Literal["total", "media"]
Granularity = Literal["day", "week", "month"]

RAW_METRICS = get_args(RawMetric)
REPORT_TYPES = get_args(ReportType)
ROLES = get_args(Role)
COST_VAT = get_args(CostVat)
LEVELS = get_args(Level)
GRANULARITIES = get_args(Granularity)

# 열 문자는 A, AB, ABC처럼 대문자 1~3자
COLUMN_PATTERN = re.compile(r"[A-Z]{1,3}")


@dataclass(frozen=True)
class PairUnit:
    """두 기간 표에서 비교 단위 하나(합계 또는 매체)의 전주 행과 이번 주 행."""

    name: str
    level: Level
    prev_row: int
    curr_row: int


@dataclass(frozen=True)
class PairTable:
    """같은 단위의 전주·이번 주 값을 행으로 짚는 표."""

    sheet: str
    title: str
    role: Role
    cost_vat: CostVat
    prev_label: str | None
    curr_label: str | None
    prev_columns: dict[str, str]
    curr_columns: dict[str, str]
    units: tuple[PairUnit, ...]


@dataclass(frozen=True)
class RowMetricUnit:
    """지표가 행인 표에서 비교 단위 하나(합계 또는 매체)의 지표별 행 번호."""

    name: str
    level: Level
    rows: dict[str, int]


@dataclass(frozen=True)
class RowMetricTable:
    """행은 단위+지표, 열은 기간(전주 열·이번 주 열)인 표."""

    sheet: str
    title: str
    role: Role
    cost_vat: CostVat
    prev_label: str | None
    curr_label: str | None
    prev_column: str
    curr_column: str
    units: tuple[RowMetricUnit, ...]


@dataclass(frozen=True)
class SeriesTable:
    """날짜별 행으로 된 표. 표 하나가 비교 단위 하나다."""

    sheet: str
    title: str
    cost_vat: CostVat
    granularity: Granularity
    date_column: str
    first_row: int
    last_row: int
    unit_name: str
    level: Level
    columns: dict[str, str]


@dataclass(frozen=True)
class ItemTable:
    """한 기간에 항목 여러 개(소재, 키워드)가 있는 표."""

    sheet: str
    title: str
    period_label: str | None
    item_column: str
    first_row: int
    last_row: int
    columns: dict[str, str]


@dataclass(frozen=True)
class NoteRange:
    """사람이 쓴 의견이 적힌 칸 범위."""

    sheet: str
    title: str
    column: str
    first_row: int
    last_row: int


@dataclass(frozen=True)
class IgnoredBlock:
    """분석에 쓰지 않는 블록. 디버깅용으로 시트와 제목만 남긴다."""

    sheet: str
    title: str


@dataclass(frozen=True)
class ReportMap:
    """보고서 하나의 구조를 해석한 전체 결과."""

    report_type: ReportType
    report_title: str | None
    pair_tables: tuple[PairTable, ...]
    series_tables: tuple[SeriesTable, ...]
    item_tables: tuple[ItemTable, ...]
    notes: tuple[NoteRange, ...]
    ignored: tuple[IgnoredBlock, ...]
    row_metric_tables: tuple[RowMetricTable, ...] = ()


def _object(properties):
    """모든 키가 필수이고 다른 키는 받지 않는 객체 스키마를 만든다."""

    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _array(items):
    """목록 스키마를 만든다."""

    return {"type": "array", "items": items}


def _string():
    """문자열 스키마를 만든다."""

    return {"type": "string"}


def _nullable_string():
    """문자열 또는 null을 받는 스키마를 만든다."""

    return {"type": ["string", "null"]}


def _integer():
    """정수 스키마를 만든다."""

    return {"type": "integer"}


def _nullable_integer():
    """정수 또는 null을 받는 스키마를 만든다."""

    return {"type": ["integer", "null"]}


def _enum(values):
    """정해진 문자열 중 하나만 받는 스키마를 만든다."""

    return {"type": "string", "enum": list(values)}


def _column_map():
    """원값 지표마다 열 문자(없으면 null)를 적는 객체 스키마를 만든다."""

    return _object({metric: _nullable_string() for metric in RAW_METRICS})


# LLM 응답 틀 (필드 이름은 위 dataclass와 같다)
REPORT_MAP_SCHEMA = _object({
    "report_type": _enum(REPORT_TYPES),
    "report_title": _nullable_string(),
    "pair_tables": _array(_object({
        "sheet": _string(),
        "title": _string(),
        "role": _enum(ROLES),
        "cost_vat": _enum(COST_VAT),
        "prev_label": _nullable_string(),
        "curr_label": _nullable_string(),
        "prev_columns": _column_map(),
        "curr_columns": _column_map(),
        "units": _array(_object({
            "name": _string(),
            "level": _enum(LEVELS),
            "prev_row": _integer(),
            "curr_row": _integer(),
        })),
    })),
    "series_tables": _array(_object({
        "sheet": _string(),
        "title": _string(),
        "cost_vat": _enum(COST_VAT),
        "granularity": _enum(GRANULARITIES),
        "date_column": _string(),
        "first_row": _integer(),
        "last_row": _integer(),
        "unit_name": _string(),
        "level": _enum(LEVELS),
        "columns": _column_map(),
    })),
    "item_tables": _array(_object({
        "sheet": _string(),
        "title": _string(),
        "period_label": _nullable_string(),
        "item_column": _string(),
        "first_row": _integer(),
        "last_row": _integer(),
        "columns": _column_map(),
    })),
    "notes": _array(_object({
        "sheet": _string(),
        "title": _string(),
        "column": _string(),
        "first_row": _integer(),
        "last_row": _integer(),
    })),
    "ignored": _array(_object({
        "sheet": _string(),
        "title": _string(),
    })),
    "row_metric_tables": _array(_object({
        "sheet": _string(),
        "title": _string(),
        "role": _enum(ROLES),
        "cost_vat": _enum(COST_VAT),
        "prev_label": _nullable_string(),
        "curr_label": _nullable_string(),
        "prev_column": _string(),
        "curr_column": _string(),
        "units": _array(_object({
            "name": _string(),
            "level": _enum(LEVELS),
            "rows": _object({metric: _nullable_integer() for metric in RAW_METRICS}),
        })),
    })),
})


def _fail(path, reason):
    """어디가 왜 틀렸는지 알려 주는 ValueError를 낸다."""

    raise ValueError(f"{path or '최상위'}: {reason}")


def _join(path, key):
    """위치 경로 뒤에 키 이름을 붙인다."""

    return f"{path}.{key}" if path else key


def _field_names(cls):
    """dataclass의 필드 이름을 선언 순서대로 돌려준다."""

    return tuple(field.name for field in fields(cls))


def _object_at(value, path, keys):
    """값이 객체이고 키가 빠짐도 남음도 없는지 확인한다."""

    if not isinstance(value, dict):
        _fail(path, "객체여야 해요")

    for key in keys:
        if key not in value:
            _fail(path, f"'{key}' 키가 없어요")

    for key in value:
        if key not in keys:
            _fail(path, f"모르는 키 '{key}'가 있어요")

    return value


def _list_at(value, path, parse_item):
    """값이 목록인지 확인하고, 항목을 하나씩 바꿔 tuple로 돌려준다."""

    if not isinstance(value, list):
        _fail(path, "목록이어야 해요")

    return tuple(
        parse_item(item, f"{path}[{index}]") for index, item in enumerate(value)
    )


def _text(value, path):
    """비어 있지 않은 문자열인지 확인하고, 앞뒤 공백을 잘라 돌려준다."""

    if not isinstance(value, str) or not value.strip():
        _fail(path, "비어 있지 않은 문자열이어야 해요")

    return value.strip()


def _optional_text(value, path):
    """문자열이면 앞뒤 공백을 잘라 돌려주고, 비어 있거나 null이면 None을 돌려준다."""

    if value is None:
        return None

    if not isinstance(value, str):
        _fail(path, "문자열 또는 null이어야 해요")

    return value.strip() or None


def _choice(value, path, allowed):
    """허용한 값 중 하나인지 확인한다."""

    if value not in allowed:
        _fail(path, f"{', '.join(allowed)} 중 하나여야 해요")

    return value


def _column(value, path):
    """열 문자(대문자 1~3자)인지 확인한다."""

    if not isinstance(value, str) or not COLUMN_PATTERN.fullmatch(value):
        _fail(path, "대문자 1~3자의 열 문자여야 해요")

    return value


def _row(value, path):
    """행 번호(1 이상의 정수)인지 확인한다."""

    # True/False는 파이썬에서 int로 취급되므로 따로 거른다
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        _fail(path, "1 이상의 정수여야 해요")

    return value


def _check_row_order(table, path):
    """시작 행이 끝 행보다 뒤에 있지 않은지 확인한다."""

    if table.first_row > table.last_row:
        _fail(path, "first_row는 last_row보다 클 수 없어요")


def _columns(value, path):
    """열 매핑 객체를 검사하고, null인 지표를 뺀 dict로 바꾼다."""

    data = _object_at(value, path, RAW_METRICS)
    columns = {
        metric: _column(data[metric], _join(path, metric))
        for metric in RAW_METRICS
        if data[metric] is not None
    }

    if not columns:
        _fail(path, "열이 지정된 지표가 하나는 있어야 해요")

    return columns


def _pair_unit(value, path):
    """dict를 PairUnit으로 바꾼다."""

    data = _object_at(value, path, _field_names(PairUnit))

    return PairUnit(
        name=_text(data["name"], _join(path, "name")),
        level=_choice(data["level"], _join(path, "level"), LEVELS),
        prev_row=_row(data["prev_row"], _join(path, "prev_row")),
        curr_row=_row(data["curr_row"], _join(path, "curr_row")),
    )


def _pair_table(value, path):
    """dict를 PairTable로 바꾼다. 비교 단위가 하나도 없으면 거절한다."""

    data = _object_at(value, path, _field_names(PairTable))

    table = PairTable(
        sheet=_text(data["sheet"], _join(path, "sheet")),
        title=_text(data["title"], _join(path, "title")),
        role=_choice(data["role"], _join(path, "role"), ROLES),
        cost_vat=_choice(data["cost_vat"], _join(path, "cost_vat"), COST_VAT),
        prev_label=_optional_text(data["prev_label"], _join(path, "prev_label")),
        curr_label=_optional_text(data["curr_label"], _join(path, "curr_label")),
        prev_columns=_columns(data["prev_columns"], _join(path, "prev_columns")),
        curr_columns=_columns(data["curr_columns"], _join(path, "curr_columns")),
        units=_list_at(data["units"], _join(path, "units"), _pair_unit),
    )

    if not table.units:
        _fail(_join(path, "units"), "단위가 하나는 있어야 해요")

    return table


def _metric_rows(value, path):
    """지표별 행 번호 객체를 검사하고, null인 지표를 뺀 dict로 바꾼다."""

    data = _object_at(value, path, RAW_METRICS)
    rows = {
        metric: _row(data[metric], _join(path, metric))
        for metric in RAW_METRICS
        if data[metric] is not None
    }

    if not rows:
        _fail(path, "행이 지정된 지표가 하나는 있어야 해요")

    return rows


def _row_metric_unit(value, path):
    """dict를 RowMetricUnit으로 바꾼다."""

    data = _object_at(value, path, _field_names(RowMetricUnit))

    return RowMetricUnit(
        name=_text(data["name"], _join(path, "name")),
        level=_choice(data["level"], _join(path, "level"), LEVELS),
        rows=_metric_rows(data["rows"], _join(path, "rows")),
    )


def _row_metric_table(value, path):
    """dict를 RowMetricTable로 바꾼다. 비교 단위가 하나도 없으면 거절한다."""

    data = _object_at(value, path, _field_names(RowMetricTable))

    table = RowMetricTable(
        sheet=_text(data["sheet"], _join(path, "sheet")),
        title=_text(data["title"], _join(path, "title")),
        role=_choice(data["role"], _join(path, "role"), ROLES),
        cost_vat=_choice(data["cost_vat"], _join(path, "cost_vat"), COST_VAT),
        prev_label=_optional_text(data["prev_label"], _join(path, "prev_label")),
        curr_label=_optional_text(data["curr_label"], _join(path, "curr_label")),
        prev_column=_column(data["prev_column"], _join(path, "prev_column")),
        curr_column=_column(data["curr_column"], _join(path, "curr_column")),
        units=_list_at(data["units"], _join(path, "units"), _row_metric_unit),
    )

    if not table.units:
        _fail(_join(path, "units"), "단위가 하나는 있어야 해요")

    return table


def _series_table(value, path):
    """dict를 SeriesTable로 바꾼다."""

    data = _object_at(value, path, _field_names(SeriesTable))

    table = SeriesTable(
        sheet=_text(data["sheet"], _join(path, "sheet")),
        title=_text(data["title"], _join(path, "title")),
        cost_vat=_choice(data["cost_vat"], _join(path, "cost_vat"), COST_VAT),
        granularity=_choice(
            data["granularity"], _join(path, "granularity"), GRANULARITIES
        ),
        date_column=_column(data["date_column"], _join(path, "date_column")),
        first_row=_row(data["first_row"], _join(path, "first_row")),
        last_row=_row(data["last_row"], _join(path, "last_row")),
        unit_name=_text(data["unit_name"], _join(path, "unit_name")),
        level=_choice(data["level"], _join(path, "level"), LEVELS),
        columns=_columns(data["columns"], _join(path, "columns")),
    )
    _check_row_order(table, path)

    return table


def _item_table(value, path):
    """dict를 ItemTable로 바꾼다."""

    data = _object_at(value, path, _field_names(ItemTable))

    table = ItemTable(
        sheet=_text(data["sheet"], _join(path, "sheet")),
        title=_text(data["title"], _join(path, "title")),
        period_label=_optional_text(
            data["period_label"], _join(path, "period_label")
        ),
        item_column=_column(data["item_column"], _join(path, "item_column")),
        first_row=_row(data["first_row"], _join(path, "first_row")),
        last_row=_row(data["last_row"], _join(path, "last_row")),
        columns=_columns(data["columns"], _join(path, "columns")),
    )
    _check_row_order(table, path)

    return table


def _note_range(value, path):
    """dict를 NoteRange로 바꾼다."""

    data = _object_at(value, path, _field_names(NoteRange))

    note = NoteRange(
        sheet=_text(data["sheet"], _join(path, "sheet")),
        title=_text(data["title"], _join(path, "title")),
        column=_column(data["column"], _join(path, "column")),
        first_row=_row(data["first_row"], _join(path, "first_row")),
        last_row=_row(data["last_row"], _join(path, "last_row")),
    )
    _check_row_order(note, path)

    return note


def _ignored_block(value, path):
    """dict를 IgnoredBlock으로 바꾼다."""

    data = _object_at(value, path, _field_names(IgnoredBlock))

    return IgnoredBlock(
        sheet=_text(data["sheet"], _join(path, "sheet")),
        title=_text(data["title"], _join(path, "title")),
    )


def _check_pair_cells(table, path):
    """두 기간 표의 단위마다 같은 칸을 두 번 가리키는 매핑이 없는지 확인한다."""

    for index, unit in enumerate(table.units):
        unit_path = f"{path}.units[{index}]"
        prev_cells = {
            metric: (column, unit.prev_row)
            for metric, column in table.prev_columns.items()
        }
        curr_cells = {
            metric: (column, unit.curr_row)
            for metric, column in table.curr_columns.items()
        }

        for cells in (prev_cells, curr_cells):
            if len(set(cells.values())) < len(cells):
                _fail(unit_path, "서로 다른 지표가 같은 칸을 가리켜요")

        for metric, cell in prev_cells.items():
            if curr_cells.get(metric) == cell:
                _fail(unit_path, "두 기간이 같은 칸을 가리켜요")


def _check_row_metric_cells(table, path):
    """지표가 행인 표에서 같은 칸을 두 번 가리키는 매핑이 없는지 확인한다."""

    if table.prev_column == table.curr_column:
        _fail(path, "두 기간이 같은 칸을 가리켜요")

    for index, unit in enumerate(table.units):
        if len(set(unit.rows.values())) < len(unit.rows):
            _fail(f"{path}.units[{index}]", "서로 다른 지표가 같은 칸을 가리켜요")


def _check_distinct_cells(report):
    """모든 형식 검사를 통과한 뒤, 표마다 같은 칸을 가리키는 매핑을 거절한다."""

    for index, table in enumerate(report.pair_tables):
        _check_pair_cells(table, f"pair_tables[{index}]")

    for index, table in enumerate(report.row_metric_tables):
        _check_row_metric_cells(table, f"row_metric_tables[{index}]")


def parse_report_map(data: object) -> ReportMap:
    """LLM이 돌려준 dict의 형식을 검사하고 ReportMap으로 바꾼다. 틀리면 ValueError."""

    data = _object_at(data, "", _field_names(ReportMap))

    report = ReportMap(
        report_type=_choice(data["report_type"], "report_type", REPORT_TYPES),
        report_title=_optional_text(data["report_title"], "report_title"),
        pair_tables=_list_at(data["pair_tables"], "pair_tables", _pair_table),
        series_tables=_list_at(
            data["series_tables"], "series_tables", _series_table
        ),
        item_tables=_list_at(data["item_tables"], "item_tables", _item_table),
        notes=_list_at(data["notes"], "notes", _note_range),
        ignored=_list_at(data["ignored"], "ignored", _ignored_block),
        row_metric_tables=_list_at(
            data["row_metric_tables"], "row_metric_tables", _row_metric_table
        ),
    )
    _check_distinct_cells(report)

    return report
