from datetime import date, datetime, timedelta

from aid.engine.direction import DOWN, UP
from aid.report.compute import (
    UnitMetrics,
    UnitSkipped,
    UnitValues,
    add_total,
    analyze_report,
    analyze_units,
    evaluate_unit,
    evaluate_units,
    parse_dates,
    read_pair_table,
    read_row_metric_table,
    read_series_table,
    read_units,
    to_number,
    verify_unit,
)
from aid.report.schema import (
    PairTable,
    PairUnit,
    ReportMap,
    RowMetricTable,
    RowMetricUnit,
    SeriesTable,
)

# 보고서 셀에서 두 기간의 원값을 읽는 compute.py를 확인하는 테스트.
# 2026-12-01은 화요일, 2026-12-07은 월요일이다.

TODAY = date(2026, 12, 15)

# 일별 표의 지표별 열 (A열은 날짜)
DAY_COLUMNS = {"impressions": "B", "clicks": "C", "cost": "D"}

NOT_ENOUGH_WEEKS = "비교할 수 있는 연속된 완전한 주가 2개보다 적어요"


class FakeCells:
    """dict에 담은 값을 셀처럼 꺼내 주는 가짜 구현."""

    def __init__(self, data=None):
        """(시트, 열, 행)을 키로 하는 dict를 받는다."""
        self.data = dict(data or {})

    def get(self, sheet, column, row):
        """값이 없는 칸은 None을 돌려준다."""
        return self.data.get((sheet, column, row))


def put_row(cells, row, sheet="일별", **values):
    """열 문자=값으로 적은 한 행을 채운다."""
    for column, value in values.items():
        cells.data[(sheet, column, row)] = value


def day_values(day):
    """날짜의 '일' 숫자로 노출·클릭·비용을 만든다. 날마다 달라 합산 범위가 드러난다."""
    return {"B": day.day * 100, "C": day.day, "D": day.day * 1000}


def fill_days(cells, start, end, first_row=2):
    """start부터 end까지 하루에 한 행씩 채우고 마지막 행 번호를 돌려준다."""
    row = first_row
    day = start

    while day <= end:
        put_row(cells, row, A=day, **day_values(day))
        day += timedelta(days=1)
        row += 1

    return row - 1


def week_sum(*days):
    """12월의 주어진 날짜들에 대해 기대하는 합계를 만든다."""
    total = sum(days)

    return {"impressions": total * 100, "clicks": total, "cost": total * 1000}


def series_table(last_row, granularity="day", columns=None, sheet="일별"):
    """A열이 날짜인 날짜별 표를 만든다."""
    return SeriesTable(
        sheet=sheet,
        title="일별 성과",
        cost_vat="unknown",
        granularity=granularity,
        date_column="A",
        first_row=2,
        last_row=last_row,
        unit_name="전체",
        level="total",
        columns=columns or DAY_COLUMNS,
    )


def pair_table(role="main", units=None, sheet="요약", prev_columns=None):
    """전주 값은 B·C열, 이번 주 값은 E·F열에 있는 두 기간 표를 만든다."""
    return PairTable(
        sheet=sheet,
        title="주간 비교",
        role=role,
        cost_vat="unknown",
        prev_label=None,
        curr_label=None,
        prev_columns=prev_columns or {"impressions": "B", "clicks": "C"},
        curr_columns={"impressions": "E", "clicks": "F", "cost": "G"},
        units=units or (PairUnit(name="전체", level="total", prev_row=3, curr_row=7),),
    )


def row_metric_table(role="main", sheet="지표형"):
    """전주 값은 C열, 이번 주 값은 D열에 있고 네이버(5~7행)·META(8~10행) 단위가 있는 표를 만든다."""
    return RowMetricTable(
        sheet=sheet,
        title="매체별 지표",
        role=role,
        cost_vat="unknown",
        prev_label=None,
        curr_label=None,
        prev_column="C",
        curr_column="D",
        units=(
            RowMetricUnit(
                name="네이버",
                level="media",
                rows={"impressions": 5, "clicks": 6, "cost": 7},
            ),
            RowMetricUnit(
                name="META",
                level="media",
                rows={"impressions": 8, "clicks": 9, "cost": 10},
            ),
        ),
    )


def fill_row_metric(cells, sheet="지표형"):
    """지표가 행인 표에 네이버·META의 전주(C열)·이번 주(D열) 값을 채운다."""
    put_row(cells, 5, sheet=sheet, C=1000, D=1200)
    put_row(cells, 6, sheet=sheet, C=10, D=18)
    put_row(cells, 7, sheet=sheet, C=5000, D=6600)
    put_row(cells, 8, sheet=sheet, C=2000, D=2500)
    put_row(cells, 9, sheet=sheet, C=40, D=60)
    put_row(cells, 10, sheet=sheet, C=9000, D=10000)


# 숫자 칸 12345, 12.5를 넣어 그대로 실수가 되는지 확인
def test_to_number_plain_numbers():
    for value, expected in ((12345, 12345.0), (12.5, 12.5)):
        result = to_number(value)

        assert result == expected
        assert isinstance(result, float)


# 쉼표·원 표시가 붙은 글자 숫자를 넣어 숫자로 읽는지 확인
def test_to_number_text_numbers():
    assert to_number("12,345") == 12345.0
    assert to_number(" ₩12,345 ") == 12345.0
    assert to_number("1,234원") == 1234.0


# 빈 칸과 "-"를 넣어 0으로 읽는지 확인
def test_to_number_empty_as_zero():
    for value in (None, "", "  ", "-"):
        assert to_number(value) == 0.0


# 오류 값·글자·bool·nan·inf를 넣어 읽기 실패(None)가 되는지 확인
def test_to_number_unreadable():
    for value in ("#VALUE!", "abc", True, "nan", "inf"):
        assert to_number(value) is None


# 날짜 형식 칸을 넣어 그대로 날짜가 되는지 확인
def test_parse_dates_date_cells():
    values = [datetime(2026, 12, 1, 0, 0), date(2026, 12, 2)]

    assert parse_dates(values, TODAY) == [date(2026, 12, 1), date(2026, 12, 2)]


# 연도가 있는 글자 날짜 형식들을 하나씩 넣어 읽히는지 확인
def test_parse_dates_text_with_year():
    for text in (
        "2026-12-01",
        "2026.12.01",
        "2026/12/01",
        "2026. 12. 1.",
        "2026년 12월 1일",
    ):
        assert parse_dates([text], TODAY) == [date(2026, 12, 1)]


# 미국식 월/일/연도 글자(요일 괄호 포함)를 넣어 날짜로 읽히는지 확인
def test_parse_dates_month_day_year():
    assert parse_dates(["8/30/2024", "12/1/2025", "8/30/2024(금)"], TODAY) == [
        date(2024, 8, 30),
        date(2025, 12, 1),
        date(2024, 8, 30),
    ]


# 달력에 없는 미국식 날짜를 넣어 None이 되는지 확인
def test_parse_dates_month_day_year_invalid():
    assert parse_dates(["13/1/2024", "2/30/2024"], TODAY) == [None, None]


# 연도 없는 날짜들을 넣어 오늘의 연도로 읽는지 확인
def test_parse_dates_text_without_year():
    assert parse_dates(["12/01(화)", "12.02", "12월 3일"], TODAY) == [
        date(2026, 12, 1),
        date(2026, 12, 2),
        date(2026, 12, 3),
    ]


# 오늘보다 뒤인 연도 없는 날짜를 넣어 작년으로 읽는지 확인
def test_parse_dates_future_means_last_year():
    assert parse_dates(["12/29"], date(2027, 1, 5)) == [date(2026, 12, 29)]


# 12월과 1월에 걸친 날짜를 오래된 순·최신순으로 넣어 연도가 맞는지 확인
def test_parse_dates_year_rollover():
    today = date(2027, 1, 10)

    assert parse_dates(["12/30", "12/31", "01/01"], today) == [
        date(2026, 12, 30),
        date(2026, 12, 31),
        date(2027, 1, 1),
    ]
    assert parse_dates(["01/01", "12/31", "12/30"], today) == [
        date(2027, 1, 1),
        date(2026, 12, 31),
        date(2026, 12, 30),
    ]


# 날짜가 아닌 칸과 없는 날짜를 넣어 None이 되는지 확인
def test_parse_dates_unreadable():
    assert parse_dates([None, "", "합계", "2/30"], TODAY) == [None, None, None, None]


# 이전·이번 기간의 행과 열이 다른 표를 넣어 값·기본 라벨·역할을 확인
def test_read_pair_table_values():
    cells = FakeCells()
    put_row(cells, 3, sheet="요약", B=1000, C=10)
    put_row(cells, 7, sheet="요약", E=2000, F=30, G="5,000원")

    [unit] = read_pair_table(pair_table(role="check"), cells)

    assert unit.prev == {"impressions": 1000.0, "clicks": 10.0}
    assert unit.curr == {"impressions": 2000.0, "clicks": 30.0, "cost": 5000.0}
    assert (unit.prev_label, unit.curr_label) == ("이전 기간", "이번 기간")
    assert unit.role == "check"
    assert unit.period_note is None
    assert unit.notices == ()


# 이번 기간 클릭 칸에 "#VALUE!"를 넣어 그 지표만 None이 되는지 확인
def test_read_pair_table_unreadable_cell():
    cells = FakeCells()
    put_row(cells, 3, sheet="요약", B=1000, C=10)
    put_row(cells, 7, sheet="요약", E=2000, F="#VALUE!", G=5000)

    [unit] = read_pair_table(pair_table(), cells)

    assert unit.curr == {"impressions": 2000.0, "clicks": None, "cost": 5000.0}
    assert unit.prev == {"impressions": 1000.0, "clicks": 10.0}


# 지표가 행인 표를 지표마다 행, 기간마다 열로 읽고 빈 라벨은 기본 라벨이 되는지 확인
def test_read_row_metric_table_values():
    cells = FakeCells()
    fill_row_metric(cells)

    naver, meta = read_row_metric_table(row_metric_table(role="check"), cells)

    assert naver.prev == {"impressions": 1000.0, "clicks": 10.0, "cost": 5000.0}
    assert naver.curr == {"impressions": 1200.0, "clicks": 18.0, "cost": 6600.0}
    assert meta.prev == {"impressions": 2000.0, "clicks": 40.0, "cost": 9000.0}
    assert meta.curr == {"impressions": 2500.0, "clicks": 60.0, "cost": 10000.0}
    assert (naver.prev_label, naver.curr_label) == ("이전 기간", "이번 기간")
    assert (naver.role, meta.role) == ("check", "check")
    assert (naver.name, meta.name) == ("네이버", "META")
    assert naver.period_note is None
    assert naver.notices == ()


# 네이버 이번 주 클릭 칸에 "#VALUE!"를 넣어 그 지표만 None이 되는지 확인
def test_read_row_metric_table_unreadable_cell():
    cells = FakeCells()
    fill_row_metric(cells)
    put_row(cells, 6, sheet="지표형", D="#VALUE!")

    naver, _ = read_row_metric_table(row_metric_table(), cells)

    assert naver.curr == {"impressions": 1200.0, "clicks": None, "cost": 6600.0}
    assert naver.prev == {"impressions": 1000.0, "clicks": 10.0, "cost": 5000.0}


# 12/01~12/27 매일 값을 넣어 마지막 두 완전한 주를 비교하는지 확인
def test_read_series_day_last_two_weeks():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 1), date(2026, 12, 27))

    unit = read_series_table(series_table(last_row), cells, TODAY)

    assert unit.prev == week_sum(*range(14, 21))
    assert unit.curr == week_sum(*range(21, 28))
    assert (unit.prev_label, unit.curr_label) == ("12/14~12/20", "12/21~12/27")
    assert unit.period_note == (
        "전체 기간 12/01~12/27 중 12/14~12/20 vs 12/21~12/27 비교(월~일 주 단위 합산)"
    )
    assert unit.role == "main"


# 마지막 날(12/27)을 0으로 넣어 그 주를 빼고 앞의 두 주를 비교하는지 확인
def test_read_series_day_trailing_zero_trimmed():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 7), date(2026, 12, 27))
    put_row(cells, last_row, B=0, C=0, D=0)

    unit = read_series_table(series_table(last_row), cells, TODAY)

    assert unit.prev == week_sum(*range(7, 14))
    assert unit.curr == week_sum(*range(14, 21))
    assert unit.period_note.startswith("전체 기간 12/07~12/27 중")


# 첫 이틀(12/07, 12/08)을 0으로 넣어 잘라내지 않고 합산하는지 확인
def test_read_series_day_leading_zero_kept():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 7), date(2026, 12, 20))
    put_row(cells, 2, B=0, C=0, D=0)
    put_row(cells, 3, B=0, C=0, D=0)

    unit = read_series_table(series_table(last_row), cells, TODAY)

    assert unit.prev == week_sum(*range(9, 14))
    assert unit.curr == week_sum(*range(14, 21))
    assert unit.prev_label == "12/07~12/13"


# 완전한 주가 1개뿐인 12/07~12/16을 넣어 진단 못함이 되는지 확인
def test_read_series_day_not_enough_weeks():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 7), date(2026, 12, 16))

    result = read_series_table(series_table(last_row), cells, TODAY)

    assert isinstance(result, UnitSkipped)
    assert result.reason == NOT_ENOUGH_WEEKS


# 한 주를 건너뛴 두 완전한 주를 넣어 비교하지 않는지 확인
def test_read_series_day_week_gap():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 7), date(2026, 12, 13))
    last_row = fill_days(
        cells, date(2026, 12, 21), date(2026, 12, 27), first_row=last_row + 1
    )

    result = read_series_table(series_table(last_row), cells, TODAY)

    assert isinstance(result, UnitSkipped)
    assert result.reason == NOT_ENOUGH_WEEKS


# 빈 날짜 행과 "합계" 행(큰 값)을 끼워 넣어 합산에서 빠지는지 확인
def test_read_series_day_skips_non_date_rows():
    cells = FakeCells()
    middle = fill_days(cells, date(2026, 12, 7), date(2026, 12, 13))
    put_row(cells, middle + 1, B=999999, C=999999, D=999999)
    end = fill_days(
        cells, date(2026, 12, 14), date(2026, 12, 20), first_row=middle + 2
    )
    put_row(cells, end + 1, A="합계", B=999999, C=999999, D=999999)

    unit = read_series_table(series_table(end + 1), cells, TODAY)

    assert unit.prev == week_sum(*range(7, 14))
    assert unit.curr == week_sum(*range(14, 21))


# 12/10이 두 번 있는 표를 넣어 진단 못함이 되는지 확인
def test_read_series_day_duplicate_date():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 7), date(2026, 12, 20))
    put_row(cells, last_row + 1, A="12/10", B=1, C=1, D=1)

    result = read_series_table(series_table(last_row + 1), cells, TODAY)

    assert isinstance(result, UnitSkipped)
    assert result.reason == "같은 날짜가 여러 번 있어요"


# 날짜 칸에 "1일차" 같은 글자만 넣어 진단 못함이 되는지 확인
def test_read_series_day_no_dates():
    cells = FakeCells()

    for row in range(2, 16):
        put_row(cells, row, A=f"{row - 1}일차", B=100, C=1, D=1000)

    result = read_series_table(series_table(15), cells, TODAY)

    assert isinstance(result, UnitSkipped)
    assert result.reason == "날짜를 읽지 못했어요"


# 도달수 열이 있는 일별 표를 넣어 도달수는 빠지고 안내가 붙는지 확인
def test_read_series_day_drops_reach():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 7), date(2026, 12, 20))

    for row in range(2, last_row + 1):
        put_row(cells, row, E=50)

    table = series_table(last_row, columns={**DAY_COLUMNS, "reach": "E"})
    unit = read_series_table(table, cells, TODAY)

    assert "reach" not in unit.prev
    assert "reach" not in unit.curr
    assert unit.notices == ("도달수는 날짜별로 합칠 수 없어 제외했어요",)


# 주 단위 표에 끝 0 행과 "합계" 행을 붙여 넣어 마지막 두 주를 비교하는지 확인
def test_read_series_week_last_two_rows():
    cells = FakeCells()

    for row, week in enumerate(range(1, 5), start=2):
        put_row(cells, row, A=f"{week}주차", B=week * 100, C=week, D=week * 1000, E=week * 50)

    put_row(cells, 6, A="5주차", B=0, C=0, D=0)
    put_row(cells, 7, A="합계", B=1000, C=10, D=10000)

    columns = {**DAY_COLUMNS, "reach": "E"}
    table = series_table(7, granularity="week", columns=columns)
    unit = read_series_table(table, cells, TODAY)

    assert (unit.prev_label, unit.curr_label) == ("3주차", "4주차")
    assert unit.prev == {"impressions": 300, "clicks": 3, "cost": 3000, "reach": 150}
    assert unit.curr == {"impressions": 400, "clicks": 4, "cost": 4000, "reach": 200}
    assert unit.period_note is None
    assert unit.notices == ()

    # 날짜 형식 칸은 "MM/DD"로 적는다
    put_row(cells, 4, A=datetime(2026, 11, 30))
    put_row(cells, 5, A=datetime(2026, 12, 7))
    unit = read_series_table(table, cells, TODAY)

    assert (unit.prev_label, unit.curr_label) == ("11/30", "12/07")


# 두 기간 표(main·check)와 일별 표를 넣어 순서와 역할대로 모이는지 확인
def test_read_units_collects_all():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 7), date(2026, 12, 20))
    units = (
        PairUnit(name="매체A", level="media", prev_row=3, curr_row=7),
        PairUnit(name="매체B", level="media", prev_row=4, curr_row=8),
    )
    report_map = ReportMap(
        report_type="performance",
        report_title=None,
        pair_tables=(pair_table(units=units), pair_table(role="check", sheet="검증")),
        series_tables=(series_table(last_row),),
        item_tables=(),
        notes=(),
        ignored=(),
    )

    result = read_units(report_map, cells, TODAY)

    assert [unit.name for unit in result] == ["매체A", "매체B", "전체", "전체"]
    assert [unit.role for unit in result] == ["main", "main", "check", "main"]
    assert [unit.sheet for unit in result] == ["요약", "요약", "검증", "일별"]


# 두 기간 표, 지표가 행인 표, 일별 표 순서로 모으는지 확인
def test_read_units_includes_row_metric():
    cells = FakeCells()
    last_row = fill_days(cells, date(2026, 12, 7), date(2026, 12, 20))
    report_map = ReportMap(
        report_type="performance",
        report_title=None,
        pair_tables=(pair_table(),),
        series_tables=(series_table(last_row),),
        item_tables=(),
        notes=(),
        ignored=(),
        row_metric_tables=(row_metric_table(),),
    )

    result = read_units(report_map, cells, TODAY)

    assert len(result) == 4
    assert [unit.name for unit in result] == ["전체", "네이버", "META", "전체"]
    assert [unit.sheet for unit in result] == ["요약", "지표형", "지표형", "일별"]


# 필수 6개가 모두 변하는 기본 원값 (노출, 클릭, 비용)
BASE_PREV = {"impressions": 10000, "clicks": 100, "cost": 50000}
BASE_CURR = {"impressions": 12000, "clicks": 150, "cost": 66000}


def make_values(
    prev=None,
    curr=None,
    role="main",
    notices=(),
    name="매체A",
    level="media",
    prev_label="1주차",
    curr_label="2주차",
):
    """기본 원값에 주어진 값을 덮어써 UnitValues를 만든다."""
    return UnitValues(
        name=name,
        level=level,
        role=role,
        sheet="요약",
        table_title="주간 비교",
        prev_label=prev_label,
        curr_label=curr_label,
        period_note="12/07~12/20 비교",
        prev={**BASE_PREV, **(prev or {})},
        curr={**BASE_CURR, **(curr or {})},
        notices=notices,
    )


def rows_by_label(result):
    """지표 이름으로 줄을 찾을 수 있게 바꾼다."""
    return {row.label: row for row in result.rows}


def pairs(rows):
    """줄마다 (이전 값, 이번 값)을 뽑는다."""
    return [(row.prev, row.curr) for row in rows]


def skip_reason(prev=None, curr=None):
    """진단 못함 결과인지 확인하고 그 이유를 돌려준다."""
    result = evaluate_unit(make_values(prev=prev, curr=curr))

    assert isinstance(result, UnitSkipped)
    return result.reason


# 노출·클릭·비용을 넣어 CTR·CPC·CPM 값과 방향, 지표 이름을 확인
def test_evaluate_unit_required_metrics():
    result = evaluate_unit(make_values())

    assert [row.label for row in result.rows] == [
        "노출수", "클릭수", "매체비", "CTR", "CPC", "CPM",
    ]
    assert pairs(result.rows) == [
        (10000, 12000),
        (100, 150),
        (50000, 66000),
        (0.01, 0.0125),
        (500, 440),
        (5000, 5500),
    ]
    assert [row.direction for row in result.rows] == [
        "up", "up", "up", "up", "down", "up",
    ]
    assert [row.computed for row in result.rows] == [False] * 3 + [True] * 3
    assert all(row.included for row in result.rows)
    assert result.directions == {
        "노출수": UP, "클릭수": UP, "매체비": UP, "CTR": UP, "CPC": DOWN, "CPM": UP,
    }


# 원값이 모두 올라도 CTR·CPC·CPM은 내려가는지 확인
def test_evaluate_unit_ratio_direction_independent():
    result = evaluate_unit(
        make_values(
            prev={"impressions": 1000, "clicks": 100, "cost": 10000},
            curr={"impressions": 2000, "clicks": 150, "cost": 12000},
        )
    )

    assert [result.directions[name] for name in ("CTR", "CPC", "CPM")] == [DOWN] * 3


# 이번 기간에 비용 키가 없으면 매체비를 못 찾았다고 하는지 확인
def test_evaluate_unit_required_not_mapped():
    unit = make_values()
    del unit.curr["cost"]

    result = evaluate_unit(unit)

    assert result == UnitSkipped(
        "매체A", "media", "요약", "주간 비교", "보고서에서 매체비를 찾지 못했어요"
    )


# 이전 클릭수가 None이면 읽지 못했다고 하는지 확인
def test_evaluate_unit_required_unreadable():
    assert skip_reason(prev={"clicks": None}) == "클릭수 값을 읽지 못했어요"


# 이전 비용이 0이면 계산할 수 없다고 하는지 확인
def test_evaluate_unit_required_zero():
    assert skip_reason(prev={"cost": 0}, curr={"cost": 5000}) == (
        "매체비가 0 이하인 기간이 있어 CTR·CPC·CPM을 계산할 수 없어요"
    )


# 이번 노출수가 음수면 계산할 수 없다고 하는지 확인
def test_evaluate_unit_required_negative():
    assert skip_reason(curr={"impressions": -200}) == (
        "노출수가 0 이하인 기간이 있어 CTR·CPC·CPM을 계산할 수 없어요"
    )


# 노출수 None과 비용 키 없음이 함께면 키 없음을 먼저 알려 주는지 확인
def test_evaluate_unit_check_order():
    unit = make_values(prev={"impressions": None})
    del unit.curr["cost"]

    assert evaluate_unit(unit).reason == "보고서에서 매체비를 찾지 못했어요"


# 클릭수가 두 기간 같으면 진단 못함인지 확인
def test_evaluate_unit_required_unchanged():
    assert skip_reason(curr={"clicks": 100}) == "클릭수 변동이 없어 진단할 수 없어요"


# 원값은 달라도 CTR이 같으면 진단 못함인지 확인
def test_evaluate_unit_ratio_unchanged():
    reason = skip_reason(
        prev={"impressions": 1000, "clicks": 100, "cost": 10000},
        curr={"impressions": 2000, "clicks": 200, "cost": 30000},
    )

    assert reason == "CTR 변동이 없어 진단할 수 없어요"


# 전환 10→20, 비용 50000→60000을 넣어 전환수와 CPA가 포함되는지 확인
def test_evaluate_unit_conversions_and_cpa():
    result = evaluate_unit(
        make_values(
            prev={"conversions": 10},
            curr={"impressions": 11000, "cost": 60000, "conversions": 20},
        )
    )
    optional = result.rows[6:]

    assert [row.label for row in optional] == ["전환수", "CPA"]
    assert pairs(optional) == [(10, 20), (5000, 3000)]
    assert [row.direction for row in optional] == ["up", "down"]
    assert [row.computed for row in optional] == [False, True]
    assert all(row.included for row in optional)
    assert len(result.directions) == 8
    assert (result.directions["전환수"], result.directions["CPA"]) == (UP, DOWN)


# 전환 5→5, 비용 증가를 넣어 전환수는 빼고 CPA는 포함하는지 확인
def test_evaluate_unit_conversions_unchanged():
    result = evaluate_unit(
        make_values(prev={"conversions": 5}, curr={"conversions": 5})
    )
    rows = rows_by_label(result)

    assert not rows["전환수"].included
    assert rows["CPA"].included
    assert "전환수" not in result.directions
    assert result.directions["CPA"] == UP
    assert result.notices == ("전환수는 변동이 없어 이 지표를 빼고 진단했어요",)


# 전환 0→0을 넣어 안내 한 줄로 전환수·CPA를 빼는지 확인
def test_evaluate_unit_conversions_both_zero():
    result = evaluate_unit(
        make_values(prev={"conversions": 0}, curr={"conversions": 0})
    )
    rows = rows_by_label(result)

    assert not rows["전환수"].included
    assert "CPA" not in rows
    assert "전환수" not in result.directions
    assert result.notices == ("전환수가 두 기간 모두 0이라 전환수·CPA를 빼고 진단했어요",)


# 전환 0→5를 넣어 전환수는 포함하고 CPA만 빼는지 확인
def test_evaluate_unit_conversions_zero_one_side():
    result = evaluate_unit(
        make_values(prev={"conversions": 0}, curr={"conversions": 5})
    )

    assert result.directions["전환수"] == UP
    assert "CPA" not in rows_by_label(result)
    assert result.notices == (
        "CPA는 전환수가 0인 기간이 있어 계산하지 못해 빼고 진단했어요",
    )


# 전환과 비용이 같은 비율로 늘어 CPA가 같으면 CPA만 빼는지 확인
def test_evaluate_unit_cpa_fixed():
    result = evaluate_unit(
        make_values(
            prev={"cost": 10000, "conversions": 10},
            curr={"cost": 20000, "conversions": 20},
        )
    )

    assert rows_by_label(result)["CPA"].included is False
    assert "CPA" not in result.directions
    assert result.directions["전환수"] == UP
    assert result.notices == ("CPA는 변동이 없어 이 지표를 빼고 진단했어요",)


# 이번 전환수가 None이면 전환수·CPA 없이 안내하는지 확인
def test_evaluate_unit_optional_unreadable():
    result = evaluate_unit(
        make_values(prev={"conversions": 10}, curr={"conversions": None})
    )

    assert not {"전환수", "CPA"} & set(rows_by_label(result))
    assert result.notices == ("전환수 값을 읽지 못해 이 지표를 빼고 진단했어요",)


# 전환수 열이 없으면 행도 안내도 없는지 확인
def test_evaluate_unit_optional_not_mapped():
    result = evaluate_unit(make_values())

    assert not {"전환수", "CPA"} & set(rows_by_label(result))
    assert result.notices == ()


# 도달 5000→4000, 노출 10000→12000을 넣어 도달수와 빈도를 확인
def test_evaluate_unit_reach_and_frequency():
    result = evaluate_unit(
        make_values(prev={"reach": 5000}, curr={"reach": 4000})
    )
    optional = result.rows[6:]

    assert [row.label for row in optional] == ["도달수", "빈도"]
    assert pairs(optional) == [(5000, 4000), (2, 3)]
    assert [row.direction for row in optional] == ["down", "up"]
    assert [row.computed for row in optional] == [False, True]
    assert (result.directions["도달수"], result.directions["빈도"]) == (DOWN, UP)


# 랜딩페이지 조회수 300→250을 넣어 하락으로 포함하는지 확인
def test_evaluate_unit_landing_page_views():
    result = evaluate_unit(
        make_values(
            prev={"landing_page_views": 300}, curr={"landing_page_views": 250}
        )
    )
    row = result.rows[-1]

    assert (row.label, row.direction, row.included) == (
        "랜딩페이지 조회수", "down", True,
    )
    assert result.directions["랜딩페이지 조회수"] == DOWN


# main·check·진단 못함을 섞어 넣어 check만 빠지고 순서가 유지되는지 확인
def test_evaluate_units_main_only():
    skipped = UnitSkipped("전체", "total", "일별", "일별 성과", "날짜를 읽지 못했어요")
    first = make_values()
    last = make_values(curr={"clicks": 100})

    result = evaluate_units([first, make_values(role="check"), skipped, last])

    assert result == [evaluate_unit(first), skipped, evaluate_unit(last)]


# 단위 정보·기간 설명·기존 안내가 그대로 이어지는지 확인
def test_evaluate_unit_keeps_unit_info():
    notice = "도달수는 날짜별로 합칠 수 없어 제외했어요"
    result = evaluate_unit(
        make_values(
            prev={"conversions": 5}, curr={"conversions": 5}, notices=(notice,)
        )
    )

    assert (result.name, result.level, result.sheet, result.table_title) == (
        "매체A", "media", "요약", "주간 비교",
    )
    assert (result.prev_label, result.curr_label) == ("1주차", "2주차")
    assert result.period_note == "12/07~12/20 비교"
    assert result.notices[0] == notice
    assert len(result.notices) == 2


# 전체 행이 없으면 매체 값을 더해 전체를 맨 앞에 만드는지 확인
def test_add_total_sums_media():
    units = [
        make_values(
            prev={"impressions": 1000, "clicks": 10, "cost": 5000},
            curr={"impressions": 1200, "clicks": 20, "cost": 6000},
        ),
        make_values(
            name="매체B",
            prev={"impressions": 500, "clicks": 5, "cost": 2000},
            curr={"impressions": 400, "clicks": 4, "cost": 1000},
        ),
    ]
    original = list(units)

    result = add_total(units)
    total = result[0]

    assert units == original
    assert len(result) == 3
    assert result[1:] == original
    assert (total.name, total.level, total.role) == ("전체(매체 합산)", "total", "main")
    assert (total.sheet, total.table_title) == ("", "매체 2개 합산")
    assert (total.prev_label, total.curr_label) == ("1주차", "2주차")
    assert total.period_note == "12/07~12/20 비교"
    assert total.prev == {"impressions": 1500, "clicks": 15, "cost": 7000}
    assert total.curr == {"impressions": 1600, "clicks": 24, "cost": 7000}
    assert total.notices == ("매체 2개의 값을 더해 계산했어요",)


# 보고서에 전체 행(진단 못함 포함)이 있으면 만들지 않는지 확인
def test_add_total_skips_when_total_exists():
    media = [make_values(), make_values(name="매체B")]
    units = [make_values(name="전체", level="total"), *media]
    skipped = UnitSkipped("전체", "total", "일별", "일별 성과", "날짜를 읽지 못했어요")

    assert add_total(units) == units
    assert add_total([skipped, *media]) == [skipped, *media]


# 매체가 하나면 만들지 않는지 확인
def test_add_total_skips_single_media():
    units = [make_values()]

    assert add_total(units) == units


# 매체끼리 비교 기간이 다르면 만들지 않는지 확인
def test_add_total_skips_different_periods():
    units = [make_values(), make_values(name="매체B", curr_label="3주차")]

    assert add_total(units) == units


# 진단 못함인 매체가 있으면 만들지 않는지 확인
def test_add_total_skips_when_media_skipped():
    skipped = UnitSkipped("매체C", "media", "일별", "일별 성과", "날짜를 읽지 못했어요")
    units = [make_values(), make_values(name="매체B"), skipped]

    assert add_total(units) == units


# 판정해 보니 진단 못하는 매체(비용 0)가 있으면 합산 전체를 만들지 않는지 확인
def test_add_total_skipped_when_media_not_diagnosable():
    units = [
        make_values(
            prev={"impressions": 1000, "clicks": 10, "cost": 5000},
            curr={"impressions": 1200, "clicks": 20, "cost": 7000},
        ),
        make_values(
            name="매체B",
            prev={"impressions": 500, "clicks": 5, "cost": 0},
            curr={"impressions": 400, "clicks": 4, "cost": 0},
        ),
    ]

    result = analyze_units(units)

    assert len(result) == 2
    assert all(unit.name != "전체(매체 합산)" for unit in result)
    assert isinstance(result[0], UnitMetrics) and result[0].name == "매체A"
    assert isinstance(result[1], UnitSkipped) and result[1].name == "매체B"


# 일부 매체에만 있는 지표는 전체에서 빼고 안내하는지 확인
def test_add_total_common_metrics_only():
    units = [
        make_values(prev={"conversions": 1}, curr={"conversions": 2}),
        make_values(name="매체B"),
    ]

    total = add_total(units)[0]

    assert "conversions" not in total.prev
    assert "conversions" not in total.curr
    assert total.notices[1:] == ("전환수는 일부 매체에만 있어 전체에서는 뺐어요",)


# 한 매체라도 못 읽은 지표는 전체에서도 못 읽음인지 확인
def test_add_total_none_propagates():
    units = [make_values(curr={"clicks": None}), make_values(name="매체B")]

    total = add_total(units)[0]

    assert total.curr["clicks"] is None
    assert total.prev["clicks"] == 200


# 도달수는 매체끼리 더하지 않는지 확인
def test_add_total_drops_reach():
    reach = {"reach": 1000}
    units = [
        make_values(prev=reach, curr=reach),
        make_values(name="매체B", prev=reach, curr=reach),
    ]

    total = add_total(units)[0]

    assert "reach" not in total.prev
    assert "reach" not in total.curr
    assert total.notices[1:] == ("도달수는 매체끼리 합칠 수 없어 뺐어요",)


# 검증 단위는 더하지 않고 순서대로 남기는지 확인
def test_add_total_keeps_check_units():
    units = [
        make_values(),
        make_values(name="전체", level="total", role="check"),
        make_values(name="매체B"),
    ]

    result = add_total(units)

    assert result[0].prev["impressions"] == 20000
    assert result[1:] == units


# 이름이 달라도 값이 같으면 일치로 보는지 확인(복붙 오류)
def test_verify_unit_match_by_values():
    unit = make_values(name="매체C")
    check = make_values(name="매체B", role="check")

    assert verify_unit(unit, [check]) == "match"


# 이름은 같은데 값이 다르면 불일치로 보는지 확인
def test_verify_unit_mismatch_same_name():
    unit = make_values(name="매체B")
    check = make_values(name="매체B", role="check", curr={"impressions": 99999})

    assert verify_unit(unit, [check]) == "mismatch"


# 짝이 없으면 표시 없음인지 확인
def test_verify_unit_none():
    check = make_values(name="매체B", role="check", curr={"impressions": 99999})

    assert verify_unit(make_values(), [check]) == "none"
    assert verify_unit(make_values(), []) == "none"


# 차이 1까지는 같은 값으로 보는지 확인
def test_verify_unit_tolerance():
    near = make_values(role="check", curr={"cost": 66001})
    far = make_values(role="check", curr={"cost": 66002})

    assert verify_unit(make_values(), [near]) == "match"
    assert verify_unit(make_values(), [far]) == "mismatch"


# 전체 만들기·검증·계산을 순서대로 하고 check는 결과에서 빼는지 확인
def test_analyze_units_pipeline():
    other = {
        "prev": {"impressions": 3000, "clicks": 30, "cost": 9000},
        "curr": {"impressions": 4000, "clicks": 50, "cost": 10000},
    }
    units = [
        make_values(),
        make_values(name="매체B", **other),
        make_values(
            name="합계",
            level="total",
            role="check",
            prev={"impressions": 13000, "clicks": 130, "cost": 59000},
            curr={"impressions": 16000, "clicks": 200, "cost": 76000},
        ),
        make_values(role="check"),
    ]

    result = analyze_units(units)

    assert len(result) == 3
    assert all(isinstance(unit, UnitMetrics) for unit in result)
    assert [unit.name for unit in result] == ["전체(매체 합산)", "매체A", "매체B"]
    assert [unit.verification for unit in result] == ["match", "match", "none"]


# 셀에서 읽어 결과까지 한 번에 만드는지 확인
def test_analyze_report_reads_cells():
    cells = FakeCells()
    put_row(cells, 3, sheet="요약", B=1000, C=10, D=5000)
    put_row(cells, 4, sheet="요약", B=2000, C=30, D=8000)
    put_row(cells, 7, sheet="요약", E=1500, F=20, G=6000)
    put_row(cells, 8, sheet="요약", E=2500, F=50, G=9000)
    units = (
        PairUnit(name="매체A", level="media", prev_row=3, curr_row=7),
        PairUnit(name="매체B", level="media", prev_row=4, curr_row=8),
    )
    table = pair_table(
        units=units, prev_columns={"impressions": "B", "clicks": "C", "cost": "D"}
    )
    report_map = ReportMap(
        report_type="performance",
        report_title=None,
        pair_tables=(table,),
        series_tables=(),
        item_tables=(),
        notes=(),
        ignored=(),
    )

    result = analyze_report(report_map, cells, TODAY)

    assert len(result) == 3
    assert result[0].name == "전체(매체 합산)"
    assert pairs(result[0].rows[:3]) == [(3000, 4000), (40, 70), (13000, 15000)]


# 지표가 행인 표만 있는 보고서도 전체 합산과 매체 계산까지 되는지 확인
def test_analyze_report_row_metric():
    cells = FakeCells()
    fill_row_metric(cells)
    report_map = ReportMap(
        report_type="performance",
        report_title=None,
        pair_tables=(),
        series_tables=(),
        item_tables=(),
        notes=(),
        ignored=(),
        row_metric_tables=(row_metric_table(),),
    )

    result = analyze_report(report_map, cells, TODAY)

    assert [unit.name for unit in result] == ["전체(매체 합산)", "네이버", "META"]
    assert all(isinstance(unit, UnitMetrics) for unit in result)

    ctr = rows_by_label(result[1])["CTR"]

    assert ctr.prev == 10 / 1000
    assert ctr.curr == 18 / 1200


# 지표가 행인 검증 표로도 값 대조가 되는지 확인
def test_analyze_units_row_metric_check():
    cells = FakeCells()
    put_row(cells, 5, sheet="검증", C=BASE_PREV["impressions"], D=BASE_CURR["impressions"])
    put_row(cells, 6, sheet="검증", C=BASE_PREV["clicks"], D=BASE_CURR["clicks"])
    put_row(cells, 7, sheet="검증", C=BASE_PREV["cost"], D=BASE_CURR["cost"])
    table = RowMetricTable(
        sheet="검증",
        title="검증 표",
        role="check",
        cost_vat="unknown",
        prev_label=None,
        curr_label=None,
        prev_column="C",
        curr_column="D",
        units=(
            RowMetricUnit(
                name="매체A",
                level="media",
                rows={"impressions": 5, "clicks": 6, "cost": 7},
            ),
        ),
    )

    result = analyze_units([make_values(), *read_row_metric_table(table, cells)])

    assert len(result) == 1
    assert result[0].verification == "match"


# 도달수가 두 기간 모두 0이면 안내 한 줄로 도달수·빈도를 빼는지 확인
def test_evaluate_unit_reach_both_zero():
    result = evaluate_unit(make_values(prev={"reach": 0}, curr={"reach": 0}))
    rows = rows_by_label(result)

    assert not rows["도달수"].included
    assert "빈도" not in rows
    assert "도달수" not in result.directions
    assert result.notices == ("도달수가 두 기간 모두 0이라 도달수·빈도를 빼고 진단했어요",)
