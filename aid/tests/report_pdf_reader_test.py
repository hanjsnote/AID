from datetime import date

import pytest
from fpdf import FPDF

from aid.report.compute import UnitMetrics, analyze_report
from aid.report.pdf_reader import _PdfTable, _drop_nested_tables, read_pdf
from aid.report.reader import MAX_FILE_BYTES, TOO_LARGE_MESSAGE, ReportReadError
from aid.report.schema import ReportMap, SeriesTable

# pdf_reader(PDF → 가상 시트) 테스트. 테스트용 PDF는 fpdf2로 코드에서 만든다(글자는 영문·숫자만).

CELL_W = 25
CELL_H = 8
BROKEN_MESSAGE = "PDF 파일을 읽지 못했어요"
SCANNED_MESSAGE = "글자를 읽을 수 없는 PDF예요. 스캔한 PDF는 지원하지 않아요"


def new_pdf(**kwargs):
    """쪽 나눔이 자동으로 일어나지 않는 빈 PDF 문서를 만든다."""
    pdf = FPDF()
    pdf.set_auto_page_break(False)
    pdf.set_font("helvetica", size=9)

    return pdf


def draw_table(pdf, x, y, rows):
    """(x, y)에서 시작하는 테두리 있는 표를 그린다. 칸 하나는 25x8."""
    for r, values in enumerate(rows):
        for c, value in enumerate(values):
            pdf.set_xy(x + c * CELL_W, y + r * CELL_H)
            pdf.cell(CELL_W, CELL_H, value, border=1)


def draw_text(pdf, x, y, text):
    """테두리 없는 글자 한 줄을 (x, y)에 쓴다."""
    pdf.set_xy(x, y)
    pdf.cell(60, CELL_H, text)


def build(pdf):
    """만든 PDF를 bytes로 돌려준다."""
    return bytes(pdf.output())


def one_page(draw):
    """한 쪽짜리 PDF를 만든다. draw(pdf)가 그 쪽에 그린다."""
    pdf = new_pdf()
    pdf.add_page()
    draw(pdf)

    return build(pdf)


# 표 하나를 넣으면 시트 "PDF"의 A·B·C칸에 값이 있고 merged가 {"PDF": ()}인지 확인
def test_read_pdf_table_cells():
    data = one_page(lambda p: draw_table(p, 10, 20, [["H1", "H2", "H3"], ["a1", "b1", "c1"]]))

    wb = read_pdf(data)

    assert wb.sheet_names == ("PDF",)
    assert [wb.get("PDF", col, 1) for col in "ABC"] == ["H1", "H2", "H3"]
    assert [wb.get("PDF", col, 2) for col in "ABC"] == ["a1", "b1", "c1"]
    assert wb.merged == {"PDF": ()}


# 표 위 제목 줄은 A열 첫 행에, 빈 행 1개 뒤에 표가 오는지 확인
def test_read_pdf_text_line_above_table():
    def draw(p):
        draw_text(p, 10, 10, "Report Title")
        draw_table(p, 10, 30, [["H1", "H2"], ["a1", "b1"]])

    wb = read_pdf(one_page(draw))

    assert wb.get("PDF", "A", 1) == "Report Title"
    assert wb.get("PDF", "A", 2) is None
    assert wb.get("PDF", "A", 3) == "H1"
    assert wb.get("PDF", "B", 4) == "b1"


# 같은 높이 표 2개는 같은 행에 빈 열 1개를 띄워 놓이고, 표 옆 글자 줄은 표 아래로 가는지 확인
def test_read_pdf_side_by_side_tables():
    def draw(p):
        draw_table(p, 10, 30, [["L1", "L2"], ["l1", "l2"]])
        draw_table(p, 100, 30, [["R1", "R2"], ["r1", "r2"]])
        draw_text(p, 160, 32, "Side note")

    wb = read_pdf(one_page(draw))

    assert [wb.get("PDF", col, 1) for col in "ABCDE"] == ["L1", "L2", None, "R1", "R2"]
    assert [wb.get("PDF", col, 2) for col in "ABCDE"] == ["l1", "l2", None, "r1", "r2"]
    assert wb.get("PDF", "A", 3) is None
    assert wb.get("PDF", "A", 4) == "Side note"


# 1쪽 머리글+행, 2쪽 나머지 행이면 행 번호가 이어지고 "--- 2쪽 ---" 줄이 들어가며 열 문자는 같은지 확인
def test_read_pdf_table_continues_next_page():
    pdf = new_pdf()
    pdf.add_page()
    draw_table(pdf, 10, 20, [["Date", "Cost"], ["d1", "10"]])
    pdf.add_page()
    draw_table(pdf, 10, 20, [["d2", "20"], ["d3", "30"]])

    wb = read_pdf(build(pdf))

    assert [wb.get("PDF", "A", r) for r in (1, 2)] == ["Date", "d1"]
    assert wb.get("PDF", "A", 4) == "--- 2쪽 ---"
    assert [wb.get("PDF", "A", r) for r in (6, 7)] == ["d2", "d3"]
    assert [wb.get("PDF", "B", r) for r in (6, 7)] == ["20", "30"]


# 1쪽 글자, 2쪽 빈 쪽, 3쪽 글자이면 빈 쪽은 없는 것처럼 되고 표시 줄은 "--- 3쪽 ---"인지 확인
def test_read_pdf_skips_blank_pages():
    pdf = new_pdf()
    pdf.add_page()
    draw_table(pdf, 10, 20, [["p1", "x"], ["y", "z"]])
    pdf.add_page()
    pdf.add_page()
    draw_table(pdf, 10, 20, [["p3", "x"], ["y", "z"]])

    wb = read_pdf(build(pdf))
    values = list(wb.cells["PDF"].values())

    assert "--- 3쪽 ---" in values
    assert "--- 2쪽 ---" not in values
    assert "p3" in values


# 글자 있는 쪽이 12개이면 앞 10쪽 내용만 읽는지 확인
def test_read_pdf_text_page_limit():
    pdf = new_pdf()

    for n in range(1, 13):
        pdf.add_page()
        draw_table(pdf, 10, 20, [[f"P{n}", "x"], ["y", "z"]])

    values = list(read_pdf(build(pdf)).cells["PDF"].values())

    assert "P10" in values
    assert "P11" not in values
    assert "--- 10쪽 ---" in values
    assert "--- 11쪽 ---" not in values


# 숫자 칸에 섞인 공백은 지우고("1 5", "4 ,510,187") 글자 칸("Sub Total")은 그대로 두는지 확인
def test_read_pdf_strips_spaces_in_numbers():
    data = one_page(
        lambda p: draw_table(p, 10, 20, [["1 5", "4 ,510,187", "Sub Total"], ["P 10 %", "x", "y"]])
    )

    wb = read_pdf(data)

    assert [wb.get("PDF", col, 1) for col in "ABC"] == ["15", "4,510,187", "Sub Total"]
    assert wb.get("PDF", "A", 2) == "P 10 %"


# 글자 없는 격자와 진짜 표가 같이 있으면 빈 격자는 칸·행을 차지하지 않는지 확인
def test_read_pdf_drops_empty_table():
    def draw(p):
        draw_table(p, 10, 20, [["", "", "", ""], ["", "", "", ""]])
        draw_table(p, 10, 60, [["X", "Y"], ["1", "2"]])

    wb = read_pdf(one_page(draw))

    assert {col for col, _ in wb.cells["PDF"]} == {"A", "B"}
    assert {row for _, row in wb.cells["PDF"]} == {1, 2}
    assert wb.get("PDF", "A", 1) == "X"


# 다른 표의 영역 안에 완전히 든 표는 버리고 바깥 표만 남는지 확인
def test_drop_nested_tables():
    outer = _PdfTable((0, 0, 100, 100), [["o"]])
    inner = _PdfTable((10, 10, 50, 50), [["i"]])
    apart = _PdfTable((200, 0, 300, 50), [["a"]])

    assert _drop_nested_tables([outer, inner, apart]) == [outer, apart]


# 선만 있고 글자가 없는 PDF는 스캔 PDF 안내 문구의 오류가 나는지 확인
def test_read_pdf_scanned_error():
    def draw(p):
        p.line(10, 10, 100, 10)
        p.rect(20, 30, 50, 20)

    with pytest.raises(ReportReadError, match=SCANNED_MESSAGE):
        read_pdf(one_page(draw))


# PDF가 아닌 바이트를 넣으면 "PDF 파일을 읽지 못했어요" 오류가 나는지 확인
def test_read_pdf_broken_error():
    with pytest.raises(ReportReadError, match=BROKEN_MESSAGE):
        read_pdf(b"this is not a pdf")


# 암호가 걸린 PDF는 같은 "읽지 못했어요" 오류가 나는지 확인
def test_read_pdf_encrypted_error():
    pdf = new_pdf()
    pdf.set_encryption(owner_password="owner", user_password="user")
    pdf.add_page()
    draw_table(pdf, 10, 20, [["a", "b"], ["c", "d"]])

    with pytest.raises(ReportReadError, match=BROKEN_MESSAGE):
        read_pdf(build(pdf))


# 5MB를 넘는 바이트를 넣으면 reader와 같은 크기 오류 문구가 나는지 확인
def test_read_pdf_too_large_error():
    with pytest.raises(ReportReadError, match=TOO_LARGE_MESSAGE):
        read_pdf(b"0" * (MAX_FILE_BYTES + 1))


# to_text()에 "## 시트: PDF" 제목과 "행 | 열:값" 좌표 줄이 들어가는지 확인
def test_read_pdf_to_text():
    text = read_pdf(one_page(lambda p: draw_table(p, 10, 20, [["H1", "H2"], ["a1", "b1"]]))).to_text()

    assert "## 시트: PDF" in text
    assert "1 | A:H1 | B:H2" in text
    assert "2 | A:a1 | B:b1" in text


# 2쪽에 걸친 일별 표(2쪽에 머리글 반복)를 읽어 날짜별 표 구조로 analyze_report 하면 두 주 비교가 나오는지 확인
def test_read_pdf_series_to_analyze_report():
    header = ["Date", "Impressions", "Clicks", "Cost"]

    def day_row(index):
        day = date(2026, 11, 30).toordinal() + index
        return [
            date.fromordinal(day).isoformat(),
            str((index + 1) * 100),
            str((index + 1) * (1 if index < 7 else 2)),
            str((index + 1) * 1000 * (1 if index < 7 else 3)),
        ]

    pdf = new_pdf()
    pdf.add_page()
    draw_table(pdf, 10, 20, [header] + [day_row(i) for i in range(8)])
    pdf.add_page()
    draw_table(pdf, 10, 20, [header] + [day_row(i) for i in range(8, 14)])
    wb = read_pdf(build(pdf))
    report_map = ReportMap(
        report_type="performance",
        report_title=None,
        pair_tables=(),
        series_tables=(
            SeriesTable(
                sheet="PDF",
                title="Daily",
                cost_vat="unknown",
                granularity="day",
                date_column="A",
                first_row=2,
                last_row=19,
                unit_name="Total",
                level="total",
                columns={"impressions": "B", "clicks": "C", "cost": "D"},
            ),
        ),
        item_tables=(),
        notes=(),
        ignored=(),
    )

    result = analyze_report(report_map, wb, date(2026, 12, 15))

    assert len(result) == 1
    assert isinstance(result[0], UnitMetrics)
    assert result[0].prev_label == "11/30~12/06"
    assert result[0].curr_label == "12/07~12/13"
    assert (2800.0, 7700.0) in [(row.prev, row.curr) for row in result[0].rows]
