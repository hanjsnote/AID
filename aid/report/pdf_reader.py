import io
import re
from dataclasses import dataclass

import pdfplumber
from openpyxl.utils import get_column_letter
from pdfminer.pdfdocument import PDFException
from pdfminer.psparser import PSException
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException

from aid.report.reader import (
    MAX_COLUMNS,
    MAX_FILE_BYTES,
    MAX_SHEETS,
    TOO_LARGE_MESSAGE,
    ReportReadError,
    WorkbookData,
)

# 업로드한 PDF 보고서(bytes)를 엑셀 reader와 같은 모양(WorkbookData)의 "가상 시트"로 바꾸는 파일.
# 쪽마다 표 격자와 표 밖 글자 줄을 뽑아 행·열 번호를 붙이고, PDF 전체를 시트 "PDF" 하나로 이어 붙인다.
# 이후 구조 해석·계산·카드는 엑셀과 같은 코드를 쓴다.

SHEET_NAME = "PDF"
MAX_PDF_PAGES = 50
MAX_TEXT_PAGES = MAX_SHEETS
MAX_PDF_ROWS = 1000

UNREADABLE_MESSAGE = "PDF 파일을 읽지 못했어요"
NO_TEXT_MESSAGE = "글자를 읽을 수 없는 PDF예요. 스캔한 PDF는 지원하지 않아요"

# 공백을 뺀 값이 이 모양이면 숫자로 보고 공백을 지운다 (▲▼₩+- 기호, 숫자, 쉼표, 점, 끝의 %)
NUMBER_SHAPE = re.compile(r"[▲▼₩+\-]*[\d,.]+%?")


@dataclass(frozen=True)
class _PdfTable:
    """쪽에서 찾은 표 하나. bbox는 (x0, top, x1, bottom), rows는 칸 글자의 2차원 목록."""

    bbox: tuple[float, float, float, float]
    rows: list[list[object]]


@dataclass(frozen=True)
class _Bundle:
    """세로 범위가 겹쳐 같은 행에 나란히 놓을 표 묶음. 표는 왼쪽부터 순서대로 들어 있다."""

    tables: list[_PdfTable]
    top: float
    bottom: float


def _clean_cell(value: object) -> str | None:
    """칸 값을 정리한다. 빈 칸은 None, 숫자 모양이면 공백을 지우고, 아니면 앞뒤 공백만 뺀다."""

    if value is None:
        return None

    text = re.sub(r"\s*[\r\n]+\s*", " ", str(value)).strip()

    if not text:
        return None

    compact = re.sub(r"\s+", "", text)

    return compact if NUMBER_SHAPE.fullmatch(compact) else text


def _table_has_text(table: _PdfTable) -> bool:
    """표 안에 글자가 하나라도 있는지 확인한다. 차트 영역처럼 글자 없는 격자를 거를 때 쓴다."""

    return any(_clean_cell(value) is not None for row in table.rows for value in row)


def _is_inside(inner: tuple, outer: tuple) -> bool:
    """inner 영역이 outer 영역 안에 완전히 들어가는지 확인한다."""

    return (
        inner[0] >= outer[0]
        and inner[1] >= outer[1]
        and inner[2] <= outer[2]
        and inner[3] <= outer[3]
    )


def _drop_nested_tables(tables: list[_PdfTable]) -> list[_PdfTable]:
    """다른 표의 영역 안에 완전히 들어가는 표를 버린다. 영역이 똑같은 표는 앞의 하나만 남긴다."""

    kept = []

    for index, table in enumerate(tables):
        nested = False

        for other_index, other in enumerate(tables):
            if other_index == index or not _is_inside(table.bbox, other.bbox):
                continue

            if table.bbox != other.bbox or other_index < index:
                nested = True
                break

        if not nested:
            kept.append(table)

    return kept


def _group_side_by_side(tables: list[_PdfTable]) -> list[_Bundle]:
    """세로 범위가 겹치는 표들을 묶는다. 묶음은 위에서 아래로, 묶음 안 표는 왼쪽에서 오른쪽으로."""

    bundles: list[_Bundle] = []

    for table in sorted(tables, key=lambda t: (t.bbox[1], t.bbox[0])):
        top, bottom = table.bbox[1], table.bbox[3]

        if bundles and top < bundles[-1].bottom:
            last = bundles.pop()
            tables_in = sorted(last.tables + [table], key=lambda t: t.bbox[0])
            bundles.append(_Bundle(tables_in, last.top, max(last.bottom, bottom)))
        else:
            bundles.append(_Bundle([table], top, bottom))

    return bundles


def _page_tables(page) -> list[_PdfTable]:
    """쪽에서 쓸 표만 골라 낸다. 글자 없는 표와 다른 표 안에 든 표는 버린다."""

    found = [_PdfTable(tuple(t.bbox), t.extract()) for t in page.find_tables()]

    return _drop_nested_tables([t for t in found if _table_has_text(t)])


def _outside_lines(page, tables: list[_PdfTable]) -> list[tuple[float, str]]:
    """표 밖 글자를 줄 단위로 읽는다. (top, 글자) 목록을 돌려준다."""

    def outside(obj) -> bool:
        if obj.get("object_type") != "char":
            return True

        x = (obj["x0"] + obj["x1"]) / 2
        y = (obj["top"] + obj["bottom"]) / 2

        return not any(
            b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in (t.bbox for t in tables)
        )

    lines = page.filter(outside).extract_text_lines(return_chars=False)

    return [(line["top"], line["text"].strip()) for line in lines if line["text"].strip()]


def _page_items(
    tables: list[_PdfTable], lines: list[tuple[float, str]]
) -> list[str | _Bundle]:
    """표 묶음과 글자 줄을 놓을 순서로 늘어놓는다.

    표 묶음의 세로 범위 안에 top이 있는 글자 줄(표 옆 글자)은 표 행 사이에 끼우지 않고,
    그 묶음 바로 뒤에 top 순서대로 둔다.
    """

    bundles = _group_side_by_side(tables)
    side: dict[int, list[tuple[float, str]]] = {i: [] for i in range(len(bundles))}
    entries: list[tuple[float, int, object]] = []

    for top, text in lines:
        owner = next(
            (i for i, b in enumerate(bundles) if b.top <= top <= b.bottom), None
        )

        if owner is None:
            entries.append((top, 1, text))
        else:
            side[owner].append((top, text))

    for i, bundle in enumerate(bundles):
        entries.append((bundle.top, 0, i))

    items: list[str | _Bundle] = []

    for _, kind, payload in sorted(entries, key=lambda e: (e[0], e[1])):
        if kind == 1:
            items.append(payload)
        else:
            items.append(bundles[payload])
            items.extend(text for _, text in sorted(side[payload]))

    return items


class _SheetBuilder:
    """가상 시트에 값을 한 줄씩 쌓는 도우미. 행 번호는 쪽이 바뀌어도 이어 간다."""

    def __init__(self) -> None:
        self.cells: dict[tuple[str, int], object] = {}
        self.row = 1
        self.last_blank = False

    def full(self) -> bool:
        """행 상한(1,000행)을 넘었는지 확인한다."""

        return self.row > MAX_PDF_ROWS

    def blank(self) -> None:
        """빈 행 1개를 건너뛴다. 이미 직전이 빈 행이거나 맨 처음이면 건너뛰지 않는다."""

        if self.row > 1 and not self.last_blank:
            self.row += 1
            self.last_blank = True

    def put(self, column: int, row: int, value: str) -> None:
        """칸 하나를 넣는다. 40열이나 1,000행을 넘는 칸은 버린다."""

        if column <= MAX_COLUMNS and row <= MAX_PDF_ROWS:
            self.cells[(get_column_letter(column), row)] = value

    def add_line(self, text: str) -> None:
        """A열에 글자 한 줄을 넣고 다음 행으로 간다."""

        self.put(1, self.row, text)
        self.row += 1
        self.last_blank = False

    def add_bundle(self, bundle: _Bundle) -> None:
        """표 묶음을 같은 행에 나란히 놓는다. 앞뒤에 빈 행 1개를 둔다."""

        self.blank()
        offset = 0

        for table in bundle.tables:
            for r, values in enumerate(table.rows):
                for c, value in enumerate(values):
                    text = _clean_cell(value)

                    if text is not None:
                        self.put(offset + c + 1, self.row + r, text)

            offset += max((len(values) for values in table.rows), default=0) + 1

        self.row += max(len(t.rows) for t in bundle.tables)
        self.last_blank = False
        self.blank()


def read_pdf(data: bytes) -> WorkbookData:
    """PDF bytes를 읽어 시트 하나("PDF")짜리 WorkbookData로 만든다. 읽을 수 없으면 ReportReadError."""

    if len(data) > MAX_FILE_BYTES:
        raise ReportReadError(TOO_LARGE_MESSAGE)

    sheet = _SheetBuilder()
    text_pages = 0

    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for number, page in enumerate(pdf.pages[:MAX_PDF_PAGES], start=1):
                try:
                    if not any(c["text"].strip() for c in page.chars):
                        continue

                    if text_pages > 0:
                        sheet.add_line(f"--- {number}쪽 ---")

                    tables = _page_tables(page)
                    items = _page_items(tables, _outside_lines(page, tables))
                    text_pages += 1

                    for item in items:
                        if isinstance(item, _Bundle):
                            sheet.add_bundle(item)
                        else:
                            sheet.add_line(item)
                finally:
                    page.close()

                if text_pages >= MAX_TEXT_PAGES or sheet.full():
                    break
    except (PdfminerException, MalformedPDFException, PDFException, PSException) as e:
        raise ReportReadError(UNREADABLE_MESSAGE) from e

    if not sheet.cells:
        raise ReportReadError(NO_TEXT_MESSAGE)

    return WorkbookData(
        sheet_names=(SHEET_NAME,),
        cells={SHEET_NAME: sheet.cells},
        merged={SHEET_NAME: ()},
    )
