import io
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time
from xml.etree import ElementTree

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.cell import range_boundaries
from openpyxl.utils.exceptions import InvalidFileException

# 업로드한 엑셀 파일(bytes)을 읽는 파일.
# 읽은 값에서 ① LLM에 보낼 "셀 좌표 텍스트"와 ② compute가 값을 꺼낼 때 쓰는 조회기를 함께 만든다.
# 메모리를 아끼려고 openpyxl은 read_only 모드로 읽고, 병합 셀은 xlsx 안의 XML에서 따로 찾아 채운다.

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 300
MAX_COLUMNS = 40
MAX_SHEETS = 10
EMPTY_ROW_STOP = 20
TEXT_CELL_MAX = 100

TOO_LARGE_MESSAGE = "파일이 너무 커요. 5MB 이하 파일만 올릴 수 있어요"
UNREADABLE_MESSAGE = "엑셀 파일을 읽지 못했어요. .xlsx 파일인지 확인해 주세요"
NO_CONTENT_MESSAGE = "내용이 있는 시트를 찾지 못했어요"

# 통합 문서 XML에서 시트 → 관계 id를 잇는 속성 이름
REL_ID_ATTRIBUTE = (
    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
)


class ReportReadError(Exception):
    """엑셀을 읽을 수 없을 때 쓰는 오류. 메시지는 화면에 그대로 보여 줄 한국어 문구다."""


@dataclass(frozen=True)
class WorkbookData:
    """읽은 엑셀의 값 모음. 값 조회와 좌표 텍스트 만들기를 모두 여기서 한다."""

    sheet_names: tuple[str, ...]
    cells: dict[str, dict[tuple[str, int], object]]
    merged: dict[str, tuple[tuple[int, int, int, int], ...]]

    def get(self, sheet: str, column: str, row: int) -> object:
        """시트·열·행으로 칸 값을 꺼낸다. 시트나 칸이 없으면 None."""

        return self.cells.get(sheet.strip(), {}).get((column, row))

    def to_text(self) -> str:
        """LLM에 보낼 좌표 텍스트를 만든다. 시트마다 제목 줄 아래에 값이 있는 행만 적는다."""

        blocks = []

        for name in self.sheet_names:
            lines = [f"## 시트: {name}"]
            rows: dict[int, list[tuple[str, object]]] = {}
            anchors: dict[tuple[str, int], tuple[int, int, int, int]] = {}
            skipped: set[tuple[str, int]] = set()

            for area in self.merged.get(name, ()):
                min_col, min_row, max_col, max_row = area
                anchors[(get_column_letter(min_col), min_row)] = area

                for r in range(min_row, max_row + 1):
                    for c in range(min_col, max_col + 1):
                        if (c, r) != (min_col, min_row):
                            skipped.add((get_column_letter(c), r))

            for (column, row), value in self.cells.get(name, {}).items():
                if (column, row) in skipped:
                    continue

                label = column
                area = anchors.get((column, row))

                if area is not None:
                    label = _merged_label(area)

                rows.setdefault(row, []).append((label, value))

            for row in sorted(rows):
                items = sorted(
                    rows[row],
                    key=lambda item: column_index_from_string(item[0].split("~")[0].split("(")[0]),
                )
                parts = [f"{label}:{_format_value(value)}" for label, value in items]
                lines.append(f"{row} | " + " | ".join(parts))

            blocks.append("\n".join(lines))

        return "\n\n".join(blocks)


def _merged_label(area: tuple[int, int, int, int]) -> str:
    """병합 범위의 왼쪽 위 칸에 붙일 열 표시를 만든다. 예: B~M(~130행)."""

    min_col, min_row, max_col, max_row = area
    label = get_column_letter(min_col)

    if max_col > min_col:
        label += "~" + get_column_letter(max_col)

    if max_row > min_row:
        label += f"(~{max_row}행)"

    return label


def _is_blank(value: object) -> bool:
    """빈 칸인지 확인한다. None이거나 공백뿐인 글자면 빈 칸이다."""

    return value is None or (isinstance(value, str) and not value.strip())


def _format_value(value: object) -> str:
    """칸 값을 좌표 텍스트에 넣을 짧은 글자로 바꾼다. 원래 값은 건드리지 않는다."""

    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"

    if isinstance(value, int):
        return str(value)

    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))

        text = f"{round(value, 4):.4f}".rstrip("0").rstrip(".")

        return "0" if text in ("-0", "") else text

    if isinstance(value, datetime):
        if value.time() == time(0, 0):
            return value.strftime("%Y-%m-%d")

        return value.strftime("%Y-%m-%d %H:%M")

    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")

    if isinstance(value, time):
        return value.strftime("%H:%M")

    if isinstance(value, str):
        text = " ".join(value.replace("\r", "\n").split("\n")).strip()

        if len(text) > TEXT_CELL_MAX:
            return text[:TEXT_CELL_MAX] + "…"

        return text

    return str(value)


def _read_sheet(ws) -> tuple[dict[tuple[str, int], object], int]:
    """시트 하나의 비어 있지 않은 칸을 읽는다. 읽은 칸과 마지막으로 살펴본 행 번호를 돌려준다."""

    ws.reset_dimensions()
    cells: dict[tuple[str, int], object] = {}
    empty_run = 0
    last_row = 0

    for row_number, values in enumerate(
        ws.iter_rows(min_row=1, max_row=MAX_ROWS, max_col=MAX_COLUMNS, values_only=True),
        start=1,
    ):
        last_row = row_number
        row_empty = True

        for column_number, value in enumerate(values[:MAX_COLUMNS], start=1):
            if _is_blank(value):
                continue

            cells[(get_column_letter(column_number), row_number)] = value
            row_empty = False

        empty_run = empty_run + 1 if row_empty else 0

        if empty_run >= EMPTY_ROW_STOP:
            break

    return cells, last_row


def _sheet_xml_paths(archive: zipfile.ZipFile) -> dict[str, str]:
    """원래 시트 이름(ws.title과 같은 값) → 그 시트의 XML 경로를 만든다."""

    targets: dict[str, str] = {}

    with archive.open("xl/_rels/workbook.xml.rels") as rels:
        for _, element in ElementTree.iterparse(rels):
            if element.tag.endswith("}Relationship") or element.tag == "Relationship":
                targets[element.get("Id", "")] = element.get("Target", "")

            element.clear()

    paths: dict[str, str] = {}

    with archive.open("xl/workbook.xml") as workbook:
        for _, element in ElementTree.iterparse(workbook):
            if element.tag.endswith("}sheet") or element.tag == "sheet":
                target = targets[element.get(REL_ID_ATTRIBUTE, "")]
                path = target.lstrip("/") if target.startswith("/") else "xl/" + target
                paths[element.get("name", "")] = path

            element.clear()

    return paths


def _merged_ranges(archive: zipfile.ZipFile, path: str) -> list[str]:
    """시트 XML을 흘려 읽으며 병합 범위(예: B8:C9)만 모은다. 처리한 요소는 바로 비운다."""

    ranges: list[str] = []
    sheet_data = None

    with archive.open(path) as sheet_xml:
        for event, element in ElementTree.iterparse(sheet_xml, events=("start", "end")):
            tag = element.tag.rsplit("}", 1)[-1]

            if event == "start":
                if tag == "sheetData":
                    sheet_data = element

                continue

            if tag == "mergeCell":
                ranges.append(element.get("ref", ""))
                element.clear()
            elif tag == "row" and sheet_data is not None:
                # 빈 행이 아주 많아도 메모리가 쌓이지 않게 읽은 행을 바로 버린다
                sheet_data.clear()

    return ranges


def _fill_merged(
    cells: dict[tuple[str, int], object], ranges: list[str], last_row: int
) -> tuple[tuple[int, int, int, int], ...]:
    """병합 범위의 왼쪽 위 값을 범위 안 다른 칸에도 넣는다. 40열, 살펴본 행까지만 채우고, 채운 범위를 돌려준다."""

    filled = []

    for text in ranges:
        min_col, min_row, max_col, max_row = range_boundaries(text)
        value = cells.get((get_column_letter(min_col), min_row))

        if value is None:
            continue

        max_row = min(max_row, last_row)
        max_col = min(max_col, MAX_COLUMNS)
        filled.append((min_col, min_row, max_col, max_row))

        for row in range(min_row, max_row + 1):
            for column in range(min_col, max_col + 1):
                cells.setdefault((get_column_letter(column), row), value)

    return tuple(filled)


def read_workbook(data: bytes) -> WorkbookData:
    """엑셀 bytes를 읽어 WorkbookData로 만든다. 읽을 수 없으면 ReportReadError."""

    if len(data) > MAX_FILE_BYTES:
        raise ReportReadError(TOO_LARGE_MESSAGE)

    names: list[str] = []
    cells: dict[str, dict[tuple[str, int], object]] = {}
    merged: dict[str, tuple[tuple[int, int, int, int], ...]] = {}
    wb = None

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        read_sheets = []

        for ws in wb.worksheets:
            if len(read_sheets) >= MAX_SHEETS:
                break

            name = ws.title.strip()

            if ws.sheet_state != "visible" or name in names:
                continue

            names.append(name)
            sheet_cells, last_row = _read_sheet(ws)
            cells[name] = sheet_cells
            read_sheets.append((name, ws.title, last_row))

        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            paths = _sheet_xml_paths(archive)

            for name, title, last_row in read_sheets:
                ranges = _merged_ranges(archive, paths[title])
                merged[name] = _fill_merged(cells[name], ranges, last_row)
    except (
        zipfile.BadZipFile,
        InvalidFileException,
        KeyError,
        ElementTree.ParseError,
        ValueError,
    ) as e:
        raise ReportReadError(UNREADABLE_MESSAGE) from e
    finally:
        if wb is not None:
            wb.close()

    if not any(cells.values()):
        raise ReportReadError(NO_CONTENT_MESSAGE)

    return WorkbookData(
        sheet_names=tuple(names),
        cells=cells,
        merged={name: merged.get(name, ()) for name in names},
    )
