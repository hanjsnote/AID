from datetime import date, datetime, timedelta

from aid.report.compute import (
    UnitSkipped,
    parse_dates,
    read_pair_table,
    read_series_table,
    read_units,
    to_number,
)
from aid.report.schema import PairTable, PairUnit, ReportMap, SeriesTable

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


def pair_table(role="main", units=None, sheet="요약"):
    """전주 값은 B·C열, 이번 주 값은 E·F열에 있는 두 기간 표를 만든다."""
    return PairTable(
        sheet=sheet,
        title="주간 비교",
        role=role,
        cost_vat="unknown",
        prev_label=None,
        curr_label=None,
        prev_columns={"impressions": "B", "clicks": "C"},
        curr_columns={"impressions": "E", "clicks": "F", "cost": "G"},
        units=units or (PairUnit(name="전체", level="total", prev_row=3, curr_row=7),),
    )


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
