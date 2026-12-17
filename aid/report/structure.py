import json
import logging

from openai import OpenAI
from openpyxl.utils import column_index_from_string

from aid.report.reader import MAX_COLUMNS, WorkbookData
from aid.report.schema import REPORT_MAP_SCHEMA, ReportMap, parse_report_map

# 엑셀 좌표 텍스트를 GPT에 보내 "표 위치 지도(ReportMap)"를 받고, 시트·행·열 범위를 검사하는 파일.
# GPT가 틀린 답을 하면 이유를 알려 주고 딱 1번만 다시 요청한다.
# OpenAI 호출 오류는 잡지 않고 그대로 올려 보낸다.

STRUCTURE_MODEL = "gpt-6-luna"
STRUCTURE_REASONING = "medium"
MAX_TEXT_CHARS = 60_000

TOO_LARGE_MESSAGE = "보고서가 너무 커서 분석할 수 없어요"
UNINTERPRETABLE_MESSAGE = "보고서 구조를 해석하지 못했어요"
UNSUPPORTED_MESSAGE = "지원하지 않는 보고서예요"
NO_COMPARE_TABLE_MESSAGE = "보고서에서 비교할 표를 찾지 못했어요"

UNSUPPORTED_TYPES = ("sns", "unknown")

REQUEST_PREFIX = "아래 보고서의 표 위치 지도를 만들어.\n\n"
RETRY_TEMPLATE = (
    "이전 답은 다음 이유로 사용할 수 없어: {reason}. "
    "같은 규칙으로 고친 JSON 전체를 다시 답해."
)

logger = logging.getLogger(__name__)

# 프롬프트에 넣는 예시 정답 (아래 프롬프트의 [예시 입력]에 대한 답)
EXAMPLE_OUTPUT = {
    "report_type": "performance",
    "report_title": "가나 브랜드 주간 광고 보고서",
    "pair_tables": [
        {
            "sheet": "주간보고",
            "title": "전주 성과 / 이번 주 성과",
            "role": "main",
            "cost_vat": "included",
            "prev_label": "11/03~11/09",
            "curr_label": "11/10~11/16",
            "prev_columns": {
                "impressions": "B", "clicks": "C", "cost": "E",
                "conversions": "G", "reach": None, "landing_page_views": None,
            },
            "curr_columns": {
                "impressions": "B", "clicks": "C", "cost": "E",
                "conversions": "G", "reach": None, "landing_page_views": None,
            },
            "units": [
                {"name": "Grand Total", "level": "total", "prev_row": 8, "curr_row": 15},
                {"name": "알파검색", "level": "media", "prev_row": 5, "curr_row": 12},
                {"name": "베타SNS", "level": "media", "prev_row": 6, "curr_row": 13},
            ],
        },
        {
            "sheet": "주간보고",
            "title": "알파검색 증감",
            "role": "check",
            "cost_vat": "excluded",
            "prev_label": "전주",
            "curr_label": "이번 주",
            "prev_columns": {
                "impressions": "B", "clicks": "C", "cost": "D",
                "conversions": None, "reach": None, "landing_page_views": None,
            },
            "curr_columns": {
                "impressions": "B", "clicks": "C", "cost": "D",
                "conversions": None, "reach": None, "landing_page_views": None,
            },
            "units": [
                {"name": "알파검색", "level": "media", "prev_row": 21, "curr_row": 19},
            ],
        },
    ],
    "row_metric_tables": [],
    "series_tables": [],
    "item_tables": [],
    "notes": [
        {
            "sheet": "주간보고",
            "title": "알파검색 Insight",
            "column": "A",
            "first_row": 27,
            "last_row": 27,
        }
    ],
    "ignored": [{"sheet": "주간보고", "title": "예산 현황"}],
}

_PROMPT_BODY = """너는 광고 보고서 엑셀을 읽고, 숫자를 계산하는 프로그램이 쓸 "표 위치 지도"를 만든다.
너는 표의 종류와 위치(시트, 행, 열)만 알려 준다. 셀 값을 옮겨 적거나 계산하지 않는다.

[입력 형식]
- 시트마다 "## 시트: 이름"으로 시작한다.
- 한 줄이 한 행이다. "행번호 | 열:값 | 열:값" 형식이고, 빈 칸은 생략돼 있다.
- "B~M(~130행):값"은 병합된 칸이다. B열부터 M열까지, 이 행부터 130행까지 모두 같은 값이라는 뜻이다.
- 행 번호와 열 문자는 엑셀 좌표 그대로다. 답에는 입력에 나온 시트·행·열만 쓴다.

[보고서 종류 report_type]
- performance: 노출·클릭·비용으로 광고 성과를 보고하는 보고서
- reward: 구독·참여처럼 전환마다 정해진 단가를 내는 리워드형 광고의 보고서(노출·클릭·비용이 있다)
- sns: 팔로워·좋아요·댓글·게시물 수 같은 계정 운영 지표가 중심인 보고서
- unknown: 광고 보고서가 아니거나 판단할 수 없음
- sns나 unknown이면 pair_tables, row_metric_tables, series_tables, item_tables, notes는 모두 빈 목록으로 답한다.
- report_title: 보고서 맨 위 제목이나 표지 문구

[원값 지표 6개와 이름 사전]
- impressions: 노출, 노출수, Imps, Impressions, 오퍼월 리스트 노출
- clicks: 클릭, 클릭수, Clicks
- cost: 광고비, 비용, 매체비, 집행금액, 소진액, Cost, Spend
- conversions: 전환, 전환수, 구독, Subscription, 구매·가입처럼 보고서가 성과로 세는 행동 수
- reach: 도달, 도달수, Reach
- landing_page_views: 랜딩페이지 조회, LPV
- CTR, CPC, CPM, CPA, 빈도, 증감률, 달성률 같은 비율·단가 열은 매핑하지 않는다. 프로그램이 직접 계산한다.
- 한 표에 광고비 열이 vat+와 vat- 두 개 있으면 vat- 열을 고른다.
- 표에 없는 지표는 null로 둔다.
- 이름이 사전과 다르면 뜻이 분명히 같을 때만 매핑한다. 여러 지표로 읽힐 수 있으면(예: 방문, 참여, 유니크 노출) null로 둔다. 이름이 비슷하다는 이유만으로 매핑하지 않는다.

[표 종류 고르는 순서]
블록(제목과 그 아래 표, 또는 문장 묶음)마다 위에서부터 처음 맞는 것 하나를 고른다.
pair_tables, row_metric_tables, series_tables에는 노출·클릭·비용이 모두 있는 표만 넣는다. 셋 중 하나라도 없는 표(예: 구독자 증감·이탈 표)는 ignored다.
1. notes: 담당자가 쓴 해석·의견 문장(예: "■ ○○ Insight", 코멘트). column은 문장이 있는 열, first_row~last_row는 문장이 있는 행이다. 병합된 칸은 첫 행만 쓴다.
2. 두 기간을 비교하는 표(전주와 이번 주, 전월과 이번 달 등). 표에 날짜가 적혀 있어도 두 기간만 비교하는 구조면 여기다.
   - 행이 기간을 나누면 pair_tables다. 다음 세 모양이 모두 pair다.
     (가) 전주 표와 이번 주 표가 따로 있다(같은 열, 다른 행). 두 표를 pair 하나로 묶는다.
     (나) 한 표 안에 단위마다 전주 행과 이번 주 행이 있다.
     (다) 같은 행에 전주 열 묶음과 이번 주 열 묶음이 나란히 있다(prev_row와 curr_row가 같고 열이 다르다).
   - 열이 기간을 나누면 row_metric_tables다. 행마다 지표가 하나씩(노출, 클릭 …) 있고 열이 전주·이번 주다. prev_column과 curr_column은 두 기간의 열, units의 rows는 지표마다 그 행 번호(없으면 null)다.
   - 서로 다른 시트에 나뉜 표는 하나로 묶지 않는다. 전주 시트와 이번 주 시트가 따로 있으면 ignored로 둔다.
3. series_tables: 날짜 행이 여러 개 이어지며 한 단위(매체 하나 또는 전체)의 흐름을 기록한 표
   - granularity: 행이 하루씩이면 day, 주(1주차, 11/03~11/09 등)면 week, 월이면 month
   - date_column은 날짜 열, first_row~last_row는 첫 날짜 행부터 마지막 날짜 행까지다. 합계·평균 행은 넣지 않는다.
   - 표 하나가 단위 하나다. 같은 표에 전체(TOTAL) 열 묶음과 상품별 열 묶음이 나란히 있으면 전체 열 묶음만 columns에 넣는다.
   - 한 시트에 매체 합계 일별 표와 상품·지면·캠페인·소재별 일별 표가 함께 있으면 매체 합계 표만 series_tables에 넣고 나머지는 ignored에 넣는다. 상품·지면 이름(예: 디스플레이, 비즈보드)은 매체 이름이 아니다.
4. item_tables: 한 기간에 소재나 키워드를 여러 개 나열한 표. 상품별 표는 item이 아니라 ignored다. item_column은 항목 이름 열, period_label은 표에 적힌 기간(없으면 null)이다.
5. ignored: 나머지 전부. 예산·소진 현황, KPI 목표·달성률, 표의 숫자를 문장으로 다시 적은 요약, 제안서·향후 계획, RAW 데이터, 게재 증빙, 상품별 표, 오류값(#REF!, #VALUE!)이 많은 표. 확실하지 않은 표도 여기에 넣는다.

[role: main과 check] (pair_tables, row_metric_tables)
- main: 그 단위·기간의 원값이 처음 나오는 표
- check: 같은 단위·같은 기간의 원값이 다른 표에도 있으면 그 표는 check다(예: 증감분 표의 전주 행·이번 주 행).
- 증감·증감률 행과 열은 어느 표에서도 짚지 않는다. check 표에서도 원값 행·열만 짚는다.
- 광고비의 VAT 기준이 달라도 같은 단위·같은 기간의 원값이면 check다. VAT 차이는 프로그램이 처리한다.

[단위 units와 level]
- 매체 행은 level media, name은 표에 적힌 매체 이름 그대로 쓴다.
- 보고서 전체(모든 매체)를 합친 Grand Total·TOTAL 행이나 표만 level total로 한다.
- 매체별로 나뉜 시트나 매체별 표 안에 있는 Total·합계 표나 행은 그 매체 하나의 합계이므로 level media로 하고, unit_name은 매체 이름(시트 이름이나 표 제목에서)으로 한다. level total 단위는 보고서 전체에서 최대 1개다.
- 표 머리글의 'Daily Total'이나 표 맨 위·아래의 Total·합계 행은 그 표 하나의 합계 행이지 보고서 전체 합계가 아니다. level은 그 표가 무엇을 나타내는지(보고서 전체 / 매체 하나)로 정한다.
- Sub Total·소계·중간 합계 행과 상품·소재·캠페인 같은 하위 행은 units에 넣지 않는다.
- 표 안에 단위 이름이 없으면 표 제목이나 시트 이름에서 매체 이름을 찾는다. 시트가 매체별로 나뉘어 있으면 그 시트의 합계 표는 시트 이름을 name으로 하는 level media다. 여러 매체를 합친 보고서 전체 값일 때만 name은 "전체", level은 total이다.

[그 밖의 값]
- cost_vat: 광고비 머리글·표 제목·주석에 vat+나 VAT 포함이 있으면 included, vat-나 VAT 별도·제외가 있으면 excluded, 표기가 없으면 unknown. 표마다 따로 판단한다.
- prev_label, curr_label: 표에 적힌 기간 이름 그대로(예: "전주", "11/03~11/09"), 없으면 null
- title: 표 바로 위 제목 문구(■ 같은 기호는 뺀다). 없으면 머리글 첫 칸

[지켜야 할 것]
- 셀 값(숫자·문장)을 답에 옮겨 적지 않는다. 행 번호, 열 문자, 이름, 라벨만 쓴다.
- 서로 다른 지표가 같은 칸(같은 행과 열)을 가리키지 않는다. row_metric_tables처럼 여러 지표가 같은 기간 열을 함께 쓰는 것은 괜찮다.
- 두 기간이 같은 칸을 가리키지 않는다.
- 같은 데이터를 main으로 두 번 넣지 않는다.
- 답하기 전에, 짚은 열의 머리글과 행의 이름이 매핑한 지표·단위와 맞는지 다시 확인한다.

[예시 입력]
## 시트: 주간보고
1 | A:가나 브랜드 주간 광고 보고서
3 | A:■ 전주 성과 (11/03~11/09)
4 | A:매체 | B:노출 | C:클릭 | D:CTR | E:광고비(vat+) | F:CPC | G:전환
5 | A:알파검색 | B:1000 | C:50 | D:0.05 | E:33000 | F:660 | G:5
6 | A:베타SNS | B:8000 | C:40 | D:0.005 | E:22000 | F:550 | G:2
7 | A:Sub Total | B:9000 | C:90 | D:0.01 | E:55000 | F:611.1111 | G:7
8 | A:Grand Total | B:9000 | C:90 | D:0.01 | E:55000 | F:611.1111 | G:7
10 | A:■ 이번 주 성과 (11/10~11/16)
11 | A:매체 | B:노출 | C:클릭 | D:CTR | E:광고비(vat+) | F:CPC | G:전환
12 | A:알파검색 | B:1200 | C:66 | D:0.055 | E:35200 | F:533.3333 | G:6
13 | A:베타SNS | B:7500 | C:45 | D:0.006 | E:22000 | F:488.8889 | G:2
14 | A:Sub Total | B:8700 | C:111 | D:0.0128 | E:57200 | F:515.3153 | G:8
15 | A:Grand Total | B:8700 | C:111 | D:0.0128 | E:57200 | F:515.3153 | G:8
17 | A:■ 알파검색 증감 (vat-)
18 | A:구분 | B:노출 | C:클릭 | D:광고비
19 | A:이번 주 | B:1200 | C:66 | D:32000
20 | A:증감 | B:200 | C:16 | D:2000
21 | A:전주 | B:1000 | C:50 | D:30000
23 | A:■ 예산 현황
24 | A:월 예산 | B:3000000 | C:소진율 | D:0.42
26 | A:■ 알파검색 Insight
27 | A~G(~28행):검색 광고 클릭이 늘어 CPC가 낮아졌다. 다음 주 키워드 확장 예정

[예시 정답]
{EXAMPLE_OUTPUT}"""

# 중괄호가 많아 str.format을 쓰지 않고 자리 표시만 바꿔 끼운다
STRUCTURE_PROMPT = _PROMPT_BODY.replace(
    "{EXAMPLE_OUTPUT}", json.dumps(EXAMPLE_OUTPUT, ensure_ascii=False)
)


class ReportStructureError(Exception):
    """보고서 구조를 쓸 수 없을 때 쓰는 오류. 메시지는 화면에 그대로 보여 줄 한국어 문구다."""


def _last_row(workbook: WorkbookData, sheet: str) -> int:
    """그 시트에서 값이 있는 가장 큰 행 번호를 돌려준다. 값이 없으면 0."""

    return max((row for _, row in workbook.cells.get(sheet, {})), default=0)


def _check_sheet(workbook: WorkbookData, sheet: str, path: str) -> int:
    """시트가 있는지 확인하고, 그 시트에서 읽은 마지막 행을 돌려준다."""

    if sheet not in workbook.sheet_names:
        raise ValueError(f"{path}: 없는 시트예요")

    return _last_row(workbook, sheet)


def _check_row(row: int, last_row: int, path: str) -> None:
    """행 번호가 읽은 마지막 행을 넘지 않는지 확인한다."""

    if row > last_row:
        raise ValueError(f"{path}: 읽은 범위 밖의 행이에요")


def _check_column(column: str, path: str) -> None:
    """열 문자가 읽은 열 상한(40열)을 넘지 않는지 확인한다."""

    if column_index_from_string(column) > MAX_COLUMNS:
        raise ValueError(f"{path}: 읽은 범위 밖의 열이에요")


def _check_column_map(columns: dict[str, str], path: str) -> None:
    """열 매핑 값이 모두 읽은 열 범위 안인지 확인한다."""

    for metric, column in columns.items():
        _check_column(column, f"{path}.{metric}")


def check_ranges(report_map: ReportMap, workbook: WorkbookData) -> None:
    """ReportMap이 가리키는 시트·행·열이 실제로 읽은 범위 안인지 확인한다. 틀리면 ValueError."""

    for index, table in enumerate(report_map.pair_tables):
        path = f"pair_tables[{index}]"
        last_row = _check_sheet(workbook, table.sheet, path)
        _check_column_map(table.prev_columns, f"{path}.prev_columns")
        _check_column_map(table.curr_columns, f"{path}.curr_columns")

        for unit_index, unit in enumerate(table.units):
            unit_path = f"{path}.units[{unit_index}]"
            _check_row(unit.prev_row, last_row, f"{unit_path}.prev_row")
            _check_row(unit.curr_row, last_row, f"{unit_path}.curr_row")

    for index, table in enumerate(report_map.row_metric_tables):
        path = f"row_metric_tables[{index}]"
        last_row = _check_sheet(workbook, table.sheet, path)
        _check_column(table.prev_column, f"{path}.prev_column")
        _check_column(table.curr_column, f"{path}.curr_column")

        for unit_index, unit in enumerate(table.units):
            for metric, row in unit.rows.items():
                _check_row(row, last_row, f"{path}.units[{unit_index}].rows.{metric}")

    for index, table in enumerate(report_map.series_tables):
        path = f"series_tables[{index}]"
        last_row = _check_sheet(workbook, table.sheet, path)
        _check_column(table.date_column, f"{path}.date_column")
        _check_column_map(table.columns, f"{path}.columns")
        _check_row(table.first_row, last_row, f"{path}.first_row")
        _check_row(table.last_row, last_row, f"{path}.last_row")

    for index, table in enumerate(report_map.item_tables):
        path = f"item_tables[{index}]"
        last_row = _check_sheet(workbook, table.sheet, path)
        _check_column(table.item_column, f"{path}.item_column")
        _check_column_map(table.columns, f"{path}.columns")
        _check_row(table.first_row, last_row, f"{path}.first_row")
        _check_row(table.last_row, last_row, f"{path}.last_row")

    for index, note in enumerate(report_map.notes):
        path = f"notes[{index}]"
        last_row = _check_sheet(workbook, note.sheet, path)
        _check_column(note.column, f"{path}.column")
        _check_row(note.first_row, last_row, f"{path}.first_row")
        _check_row(note.last_row, last_row, f"{path}.last_row")


def check_levels(report_map: ReportMap) -> None:
    """main 표에서 level이 total인 단위가 2개 이상이면 ValueError. check 표는 세지 않는다."""

    total_count = 0

    for table in report_map.pair_tables:
        if table.role == "main":
            total_count += sum(unit.level == "total" for unit in table.units)

    for table in report_map.row_metric_tables:
        if table.role == "main":
            total_count += sum(unit.level == "total" for unit in table.units)

    # series 표는 항상 main이고 단위가 표 하나에 하나다
    total_count += sum(table.level == "total" for table in report_map.series_tables)

    if total_count >= 2:
        raise ValueError(
            f"level: total 단위가 {total_count}개예요. total은 보고서 전체(모든 매체) 합계 "
            "하나에만 쓰고, 매체 시트 안의 Total·합계는 그 매체의 media로 짚어야 해요"
        )


def _request(client, request_input, reasoning: str) -> str:
    """GPT에 표 위치 지도를 요청하고 답 글자를 돌려준다."""

    response = client.responses.create(
        model=STRUCTURE_MODEL,
        instructions=STRUCTURE_PROMPT,
        input=request_input,
        text={
            "format": {
                "type": "json_schema",
                "name": "report_map",
                "strict": True,
                "schema": REPORT_MAP_SCHEMA,
            }
        },
        reasoning={"effort": reasoning},
        store=False,
    )

    return response.output_text


def _parse_answer(answer: str, workbook: WorkbookData) -> ReportMap:
    """GPT 답을 ReportMap으로 바꾸고 범위를 검사한다. 지원하지 않는 종류면 바로 ReportStructureError."""

    report_map = parse_report_map(json.loads(answer))

    if report_map.report_type in UNSUPPORTED_TYPES:
        raise ReportStructureError(UNSUPPORTED_MESSAGE)

    check_ranges(report_map, workbook)
    check_levels(report_map)

    return report_map


def interpret_structure(
    workbook: WorkbookData, reasoning: str = STRUCTURE_REASONING
) -> ReportMap:
    """엑셀 좌표 텍스트를 GPT에 보내 표 위치 지도를 받는다. 쓸 수 없으면 ReportStructureError."""

    text = workbook.to_text()

    if len(text) > MAX_TEXT_CHARS:
        raise ReportStructureError(TOO_LARGE_MESSAGE)

    client = OpenAI()
    first_input = REQUEST_PREFIX + text
    answer = _request(client, first_input, reasoning)

    try:
        report_map = _parse_answer(answer, workbook)
    except ValueError as error:
        # 오류 이유만 남기고 보고서 내용·셀 값은 남기지 않는다
        logger.warning("보고서 구조 답을 사용할 수 없어 다시 요청해요: %s", error)
        retry_input = [
            {"role": "user", "content": first_input},
            {"role": "assistant", "content": answer},
            {"role": "user", "content": RETRY_TEMPLATE.format(reason=error)},
        ]
        answer = _request(client, retry_input, reasoning)

        try:
            report_map = _parse_answer(answer, workbook)
        except ValueError as retry_error:
            raise ReportStructureError(UNINTERPRETABLE_MESSAGE) from retry_error

    if not (
        report_map.pair_tables
        or report_map.row_metric_tables
        or report_map.series_tables
    ):
        raise ReportStructureError(NO_COMPARE_TABLE_MESSAGE)

    return report_map
