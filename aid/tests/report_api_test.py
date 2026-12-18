import dataclasses
import io

import openpyxl
import pytest

from datetime import date, datetime, timedelta, timezone
from fpdf import FPDF
from openai import OpenAIError
from sqlalchemy import func, select

from aid.db.models import Diagnosis, Message, ReportAnalysis, User
from aid.engine.direction import UP
from aid.engine.metrics import OPTIONAL_METRICS, REQUIRED_METRICS
from aid.report import router as report_router
from aid.report.pdf_reader import NO_TEXT_MESSAGE
from aid.report.reader import TOO_LARGE_MESSAGE, UNREADABLE_MESSAGE
from aid.report.router import (
    MAX_UPLOAD_BYTES,
    TOO_MANY_CARDS_MESSAGE,
    UNSUPPORTED_FILE_MESSAGE,
    korea_today,
)
from aid.report.opinion import OpinionResult, TableOpinion
from aid.report.schema import ItemTable, NoteRange, PairTable, PairUnit, ReportMap
from aid.report.structure import ReportStructureError
from aid.usage.limit import CARD_POINTS, REPORT_POINTS, spend, used_points

# 보고서 업로드 API(POST /api/reports)를 확인하는 테스트.
# GPT 구조 해석(interpret_structure)·패턴표·오늘 날짜만 가짜로 바꾸고, 엑셀 읽기·계산·진단은 실제 코드로 돌린다.

URL = "/api/reports"
FIXED_TODAY = date(2026, 12, 15)
NONE = "미포함"


# 가짜 엑셀 bytes를 만드는 테스트 도우미 ({시트 이름: {"A1": 값}} 모양)
def make_xlsx(sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    for name, values in sheets.items():
        ws = wb.create_sheet(name)
        for coordinate, value in values.items():
            ws[coordinate] = value

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# 매체A·매체B가 노출·클릭·비용 모두 오르는 가짜 엑셀 (비용 0이면 비용 칸만 0)
def make_report_bytes(cost=(10000, 40000)):
    sheet = {"A1": "매체", "B1": "노출", "C1": "클릭", "D1": "비용"}
    row = 2
    for media in ("매체A", "매체B"):
        for label, impressions, clicks, cost_value in (
            ("이전", 1000, 50, cost[0]),
            ("이번", 2000, 150, cost[1]),
        ):
            sheet[f"A{row}"] = f"{media}({label})"
            sheet[f"B{row}"] = impressions
            sheet[f"C{row}"] = clicks
            sheet[f"D{row}"] = cost_value
            row += 1
    return make_xlsx({"주간": sheet})


# 위 엑셀 칸을 가리키는 가짜 표 위치 지도
def make_report_map():
    columns = {"impressions": "B", "clicks": "C", "cost": "D"}
    table = PairTable(
        "주간",
        "표",
        "main",
        "excluded",
        "이전",
        "이번",
        columns,
        columns,
        (
            PairUnit("매체A", "media", 2, 3),
            PairUnit("매체B", "media", 4, 5),
        ),
    )
    return ReportMap("performance", "테스트 보고서", (table,), (), (), (), ())


# 필수 지표 6개가 모두 상승이면 매칭되는 가짜 패턴 (report_compose_test.py의 make_pattern과 같은 모양)
def make_pattern(pattern_id, required):
    return {
        "pattern_id": pattern_id,
        "required_directions": dict(zip(REQUIRED_METRICS, required)),
        "optional_directions": {m: NONE for m in OPTIONAL_METRICS},
        "selected_metric_count": 0,
        "diagnosis": "테스트 진단",
        "insight": "테스트 인사이트",
        "recommended_action": "테스트 실행 업무",
        "validation_metric": "테스트 검증 지표",
    }


@pytest.fixture(autouse=True)
def fake_gpt(monkeypatch):
    """GPT·패턴표·오늘 날짜를 가짜로 바꾸고, interpret_structure 호출 기록을 돌려줌"""
    calls = []

    def fake_interpret(workbook):
        calls.append(workbook)
        return make_report_map()

    monkeypatch.setattr("aid.report.router.interpret_structure", fake_interpret)
    monkeypatch.setattr(
        "aid.report.router.get_patterns", lambda: [make_pattern("T-1", [UP] * 6)]
    )
    monkeypatch.setattr("aid.report.router.korea_today", lambda: FIXED_TODAY)
    return calls


# 엑셀 업로드를 보내는 테스트 도우미
def upload(client, name="report.xlsx", data=None):
    if data is None:
        data = make_report_bytes()
    return client.post(
        URL, files={"file": (name, data, "application/octet-stream")}
    )


# Message, Diagnosis, ReportAnalysis 행 개수를 세는 테스트 도우미
def counts(db_session):
    return tuple(
        db_session.scalar(select(func.count()).select_from(model))
        for model in (Message, Diagnosis, ReportAnalysis)
    )


# 로그인 안 한 client로 업로드하면 401이고 아무것도 저장되지 않는지 확인
def test_upload_report_requires_login(api_client, db_session):
    response = upload(api_client)

    assert response.status_code == 401
    assert counts(db_session) == (0, 0, 0)


# 엑셀·PDF가 아닌 파일(.txt)은 GPT를 부르기 전에 422로 막는지 확인
def test_upload_report_rejects_non_xlsx(logged_in_client, fake_gpt):
    response = upload(logged_in_client, "report.txt", b"text")

    assert response.status_code == 422
    assert response.json()["detail"] == UNSUPPORTED_FILE_MESSAGE
    assert fake_gpt == []


# 확장자가 대문자(REPORT.XLSX)여도 받아 주는지 확인
def test_upload_report_accepts_uppercase_extension(logged_in_client):
    response = upload(logged_in_client, "REPORT.XLSX")

    assert response.status_code == 201


# 5MB를 넘는 파일은 GPT를 부르기 전에 422로 막는지 확인
def test_upload_report_rejects_too_large(logged_in_client, fake_gpt):
    response = upload(logged_in_client, "report.xlsx", b"x" * (MAX_UPLOAD_BYTES + 1))

    assert response.status_code == 422
    assert response.json()["detail"] == TOO_LARGE_MESSAGE
    assert fake_gpt == []


# 깨진 엑셀은 reader의 안내 문구로 422가 되고 저장되지 않는지 확인
def test_upload_report_rejects_broken_file(logged_in_client, db_session):
    response = upload(logged_in_client, "report.xlsx", b"not excel")

    assert response.status_code == 422
    assert response.json()["detail"] == UNREADABLE_MESSAGE
    assert counts(db_session) == (0, 0, 0)


# 구조 해석이 실패하면 422와 같은 문구를 주고 아무것도 저장하지 않는지 확인
def test_upload_report_structure_error_saves_nothing(
    logged_in_client, db_session, monkeypatch
):
    def raise_error(workbook):
        raise ReportStructureError("지원하지 않는 보고서예요")

    monkeypatch.setattr("aid.report.router.interpret_structure", raise_error)

    response = upload(logged_in_client)

    assert response.status_code == 422
    assert response.json()["detail"] == "지원하지 않는 보고서예요"
    assert counts(db_session) == (0, 0, 0)


# GPT 호출이 실패하면 502와 안내 문구를 주고 아무것도 저장하지 않는지 확인
def test_upload_report_openai_error_saves_nothing(
    logged_in_client, db_session, monkeypatch
):
    def raise_error(workbook):
        raise OpenAIError("fail")

    monkeypatch.setattr("aid.report.router.interpret_structure", raise_error)

    response = upload(logged_in_client)

    assert response.status_code == 502
    assert response.json()["detail"] == "AI 답변 생성 실패"
    assert counts(db_session) == (0, 0, 0)


# 정상 업로드하면 질문·답변 메시지 2개와 분석 1행이 저장되는지 확인
def test_upload_report_saves_messages_and_analysis(logged_in_client, db_session):
    response = upload(logged_in_client)

    assert response.status_code == 201
    body = response.json()
    assert body["userMessage"]["role"] == "user"
    assert body["userMessage"]["content"] == "📎 report.xlsx"
    assert body["assistantMessage"]["role"] == "assistant"
    assert body["assistantMessage"]["content"].startswith("[보고서 분석 결과]")

    assert counts(db_session)[0] == 2
    analysis = db_session.scalars(select(ReportAnalysis)).one()
    assert analysis.message_id == body["assistantMessage"]["id"]
    assert analysis.file_name == "report.xlsx"
    assert analysis.user_id == db_session.get(Message, analysis.message_id).user_id


# 추가 가능한 매체 카드 2장만 진단 행이 생기고, 참고용 전체 카드는 진단 번호가 없는지 확인
def test_upload_report_creates_diagnoses_for_recordable_cards(
    logged_in_client, db_session
):
    body = upload(logged_in_client).json()

    diagnoses = db_session.scalars(select(Diagnosis).order_by(Diagnosis.id)).all()
    assert len(diagnoses) == 2
    for diagnosis in diagnoses:
        assert diagnosis.source == "report"
        assert diagnosis.message_id == body["assistantMessage"]["id"]
        assert diagnosis.recorded_at is None

    analysis = db_session.scalars(select(ReportAnalysis)).one()
    cards = {card["unitName"]: card for card in analysis.payload["cards"]}
    assert cards["매체A"]["diagnosisId"] == diagnoses[0].id
    assert cards["매체B"]["diagnosisId"] == diagnoses[1].id
    assert cards["전체(매체 합산)"]["diagnosisId"] is None


# 응답 카드에만 recorded(False)가 붙고, 답변의 diagnosis는 없고, DB payload에는 recorded가 없는지 확인
def test_upload_report_response_cards_have_recorded_false(
    logged_in_client, db_session
):
    body = upload(logged_in_client).json()

    assistant = body["assistantMessage"]
    assert assistant["diagnosis"] is None
    assert assistant["report"]["cards"]
    assert all(card["recorded"] is False for card in assistant["report"]["cards"])

    analysis = db_session.scalars(select(ReportAnalysis)).one()
    assert all("recorded" not in card for card in analysis.payload["cards"])


# 두 매체 모두 비용이 0이라 진단이 0건이어도 메시지와 분석은 저장되는지 확인
def test_upload_report_saves_when_nothing_diagnosed(logged_in_client, db_session):
    response = upload(
        logged_in_client, data=make_report_bytes(cost=(0, 0))
    )

    assert response.status_code == 201
    assert counts(db_session) == (2, 0, 1)
    analysis = db_session.scalars(select(ReportAnalysis)).one()
    assert analysis.payload["counts"] == {
        "diagnosed": 0,
        "noMatch": 0,
        "skipped": 2,
        "aiOpinion": 0,
    }


# 폴더 경로가 붙은 파일 이름에서 마지막 파일 이름만 쓰는지 확인
def test_upload_report_strips_path_from_file_name(logged_in_client, db_session):
    body = upload(logged_in_client, "C:\\보고서\\report.xlsx").json()

    assert body["userMessage"]["content"] == "📎 report.xlsx"
    assert db_session.scalars(select(ReportAnalysis)).one().file_name == "report.xlsx"


# 계산(analyze_report)에 한국 기준 고정 날짜가 넘어가는지 확인
def test_upload_report_passes_korea_today(logged_in_client, monkeypatch):
    received = []
    original = report_router.analyze_report

    def recording(report_map, workbook, today):
        received.append(today)
        return original(report_map, workbook, today)

    monkeypatch.setattr("aid.report.router.analyze_report", recording)

    response = upload(logged_in_client)

    assert response.status_code == 201
    assert received == [FIXED_TODAY]


# korea_today가 (UTC 지금 + 9시간)의 날짜와 같은지 확인
def test_korea_today_is_utc_plus_9():
    before = (datetime.now(timezone.utc) + timedelta(hours=9)).date()
    result = korea_today()
    after = (datetime.now(timezone.utc) + timedelta(hours=9)).date()

    assert before <= result <= after


# 항목 표 1개·의견 칸 1개를 가리키는 가짜 표 위치 지도 (엑셀의 "소재"·"의견" 시트를 가리킴)
def make_opinion_report_map():
    base = make_report_map()
    item = ItemTable("소재", "소재별 성과", "12월 1주", "A", 2, 3, {"impressions": "B", "clicks": "C"})
    note = NoteRange("의견", "담당자 의견", "A", 1, 1)
    return ReportMap("performance", "테스트 보고서", base.pair_tables, (), (item,), (note,), ())


# 기본 가짜 엑셀에 "소재"·"의견" 시트를 덧붙인 bytes
def make_opinion_report_bytes():
    wb = openpyxl.load_workbook(io.BytesIO(make_report_bytes()))
    items = wb.create_sheet("소재")
    for row, values in enumerate((("봄 배너", 10000, 300), ("신상 영상", 20000, 200)), start=2):
        for column, value in zip("ABC", values):
            items[f"{column}{row}"] = value
    wb.create_sheet("의견")["A1"] = "이번 주는 봄 배너가 좋았어요"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# 재료가 있는 보고서에서 GPT 결과를 가짜로 돌려주면 DB payload와 응답 둘 다에 aiOpinion·managerNote가 ok로 담기는지 확인
def test_post_report_saves_opinions(logged_in_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "aid.report.router.interpret_structure", lambda workbook: make_opinion_report_map()
    )
    result = OpinionResult(opinions=(TableOpinion(0, ("의견1", "의견2")),))
    monkeypatch.setattr("aid.report.router.generate_opinions", lambda materials: result)

    response = upload(logged_in_client, data=make_opinion_report_bytes())

    assert response.status_code == 201
    saved = db_session.scalars(select(ReportAnalysis)).one().payload
    returned = response.json()["assistantMessage"]["report"]
    for payload in (saved, returned):
        assert payload["aiOpinion"]["status"] == "ok"
        assert payload["aiOpinion"]["items"][0]["lines"] == ["의견1", "의견2"]
        assert payload["managerNote"]["status"] == "ok"
        assert payload["managerNote"]["notes"][0]["original"]
        assert "summary" not in payload["managerNote"]["notes"][0]
        assert payload["counts"]["aiOpinion"] == 1


# GPT 결과가 None(실패)이어도 201이고 진단 행이 저장되며 두 구역이 failed인지 확인
def test_post_report_opinion_failure_still_saves(logged_in_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "aid.report.router.interpret_structure", lambda workbook: make_opinion_report_map()
    )
    monkeypatch.setattr("aid.report.router.generate_opinions", lambda materials: None)

    response = upload(logged_in_client, data=make_opinion_report_bytes())

    assert response.status_code == 201
    assert counts(db_session)[1] == 2
    payload = db_session.scalars(select(ReportAnalysis)).one().payload
    assert payload["aiOpinion"]["status"] == "failed"
    assert payload["managerNote"]["status"] == "ok"
    assert payload["managerNote"]["notes"][0]["original"]
    assert "summary" not in payload["managerNote"]["notes"][0]


# 재료가 없는 보고서는 OpenAI를 부르지 않고(부르면 실패하는 가짜) 두 구역이 none으로 저장되는지 확인
def test_post_report_without_material_skips_gpt(logged_in_client, db_session, monkeypatch):
    def fail_if_called():
        raise AssertionError("재료가 없으면 OpenAI를 부르면 안 된다")

    monkeypatch.setattr("aid.report.opinion.OpenAI", fail_if_called)

    response = upload(logged_in_client)

    assert response.status_code == 201
    payload = db_session.scalars(select(ReportAnalysis)).one().payload
    assert payload["aiOpinion"] == {"status": "none", "items": []}
    assert payload["managerNote"] == {"status": "none", "notes": []}


# 사용 점수 확인용 도우미: tester의 id
def get_tester_id(db_session):
    return db_session.scalar(select(User.id).where(User.username == "tester"))


# 매체별 (이전 클릭, 이번 클릭)을 받아 가짜 엑셀 bytes와 위치 지도를 만드는 도우미
# (노출 1000→2000, 비용 10000→40000은 모두 같고 클릭만 다르다)
def make_media_report(clicks):
    sheet = {"A1": "매체", "B1": "노출", "C1": "클릭", "D1": "비용"}
    units = []
    for index, (prev_clicks, curr_clicks) in enumerate(clicks):
        prev_row, curr_row = 2 + index * 2, 3 + index * 2
        for row, label, impressions, click, cost in (
            (prev_row, "이전", 1000, prev_clicks, 10000),
            (curr_row, "이번", 2000, curr_clicks, 40000),
        ):
            sheet[f"A{row}"] = f"매체{index}({label})"
            sheet[f"B{row}"] = impressions
            sheet[f"C{row}"] = click
            sheet[f"D{row}"] = cost
        units.append(PairUnit(f"매체{index}", "media", prev_row, curr_row))

    columns = {"impressions": "B", "clicks": "C", "cost": "D"}
    table = PairTable("주간", "표", "main", "excluded", "이전", "이번", columns, columns, tuple(units))
    return make_xlsx({"주간": sheet}), ReportMap("performance", "테스트 보고서", (table,), (), (), (), ())


# 한도가 5점 남은 사용자가 올리면 GPT(구조 해석)를 부르기 전에 429이고 저장도 없는지 확인
def test_upload_429_before_structure(logged_in_client, db_session, fake_gpt):
    user_id = get_tester_id(db_session)
    spend(user_id, 95)

    response = upload(logged_in_client)

    assert response.status_code == 429
    assert response.json()["detail"].startswith("1시간 사용 한도를 다 썼어요.")
    assert fake_gpt == []
    assert counts(db_session) == (0, 0, 0)
    assert used_points(user_id) == 95


# 깨진 엑셀은 GPT 전에 실패하므로 점수가 차감되지 않는지 확인
def test_upload_read_error_no_points(logged_in_client, db_session):
    response = upload(logged_in_client, "report.xlsx", b"not excel")

    assert response.status_code == 422
    assert used_points(get_tester_id(db_session)) == 0


# 매체 2장 + 참고용 전체 1장 = 카드 3장이면 보고서 10점 + 카드 15점 = 25점이 차감되는지 확인
def test_upload_spends_report_and_card_points(logged_in_client, db_session):
    response = upload(logged_in_client)

    assert response.status_code == 201
    assert used_points(get_tester_id(db_session)) == REPORT_POINTS + 3 * CARD_POINTS


# 미리 76점을 쓰면 보고서 10점은 통과(86점)하지만 카드 15점을 더하면 101점이 되어 429이고, 저장도 의견 GPT 호출도 없는지 확인
def test_upload_429_after_matching(logged_in_client, db_session, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "aid.report.router.generate_opinions", lambda materials: calls.append(materials)
    )
    user_id = get_tester_id(db_session)
    spend(user_id, 76)

    response = upload(logged_in_client)

    assert response.status_code == 429
    assert counts(db_session) == (0, 0, 0)
    assert used_points(user_id) == 86
    assert calls == []


# 패턴이 안 맞는 단위(noMatch 카드)는 점수를 받지 않고, 매칭된 카드 수만큼만 차감되는지 확인
def test_upload_no_match_card_free(logged_in_client, db_session, monkeypatch):
    data, report_map = make_media_report([(50, 150), (50, 150), (150, 50)])
    monkeypatch.setattr("aid.report.router.interpret_structure", lambda workbook: report_map)

    response = upload(logged_in_client, data=data)

    assert response.status_code == 201
    counts_in_payload = db_session.scalars(select(ReportAnalysis)).one().payload["counts"]
    assert counts_in_payload["noMatch"] >= 1
    matched = counts_in_payload["diagnosed"]
    assert used_points(get_tester_id(db_session)) == REPORT_POINTS + matched * CARD_POINTS


# 매체 18개가 모두 오르면 카드가 19장이라 422(안내 문구)이고 저장 없이 보고서 점수 10점만 차감되는지 확인
def test_upload_422_too_many_cards(logged_in_client, db_session, monkeypatch):
    data, report_map = make_media_report([(50, 150)] * 18)
    monkeypatch.setattr("aid.report.router.interpret_structure", lambda workbook: report_map)

    response = upload(logged_in_client, data=data)

    assert response.status_code == 422
    assert response.json()["detail"] == TOO_MANY_CARDS_MESSAGE
    assert counts(db_session) == (0, 0, 0)
    assert used_points(get_tester_id(db_session)) == REPORT_POINTS


# 테두리 표 PDF bytes를 만드는 테스트 도우미 (매체 2개의 이전·이번 노출·클릭·비용, 영문·숫자만)
def make_pdf_table_bytes():
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    rows = [
        ("Media", "Impr", "Clicks", "Cost"),
        ("A (prev)", 1000, 50, 10000),
        ("A (curr)", 2000, 150, 40000),
        ("B (prev)", 1000, 50, 10000),
        ("B (curr)", 2000, 150, 40000),
    ]
    for row in rows:
        for value in row:
            pdf.cell(30, 8, str(value), border=1)
        pdf.ln()
    return bytes(pdf.output())


# 선만 있고 글자가 없는 (스캔 같은) PDF bytes를 만드는 테스트 도우미
def make_scanned_pdf_bytes():
    pdf = FPDF()
    pdf.add_page()
    pdf.rect(20, 20, 100, 40)
    pdf.line(20, 40, 120, 40)
    return bytes(pdf.output())


# 테두리 표 PDF를 올리면 엑셀과 같은 규칙으로 카드·진단이 저장되고 사용 한도가 차감되는지 확인
def test_upload_pdf_report(logged_in_client, db_session, monkeypatch):
    pdf_map = make_report_map()
    pdf_map = ReportMap(
        pdf_map.report_type,
        pdf_map.report_title,
        (dataclasses.replace(pdf_map.pair_tables[0], sheet="PDF"),),
        (), (), (), (),
    )
    monkeypatch.setattr("aid.report.router.interpret_structure", lambda workbook: pdf_map)

    response = upload(logged_in_client, "report.pdf", make_pdf_table_bytes())

    assert response.status_code == 201
    body = response.json()
    assert body["userMessage"]["content"] == "📎 report.pdf"
    assert body["assistantMessage"]["report"]["cards"]

    diagnoses = db_session.scalars(select(Diagnosis).order_by(Diagnosis.id)).all()
    assert len(diagnoses) == 2
    analysis = db_session.scalars(select(ReportAnalysis)).one()
    cards = {card["unitName"]: card for card in analysis.payload["cards"]}
    assert cards["매체A"]["diagnosisId"] == diagnoses[0].id
    assert cards["매체B"]["diagnosisId"] == diagnoses[1].id
    assert cards["전체(매체 합산)"]["diagnosisId"] is None
    assert used_points(get_tester_id(db_session)) == REPORT_POINTS + 3 * CARD_POINTS


# 글자가 없는 PDF는 스캔 안내 문구로 422이고, 저장도 사용 한도 차감도 없는지 확인
def test_upload_scanned_pdf_422(logged_in_client, db_session, fake_gpt):
    response = upload(logged_in_client, "scan.pdf", make_scanned_pdf_bytes())

    assert response.status_code == 422
    assert response.json()["detail"] == NO_TEXT_MESSAGE
    assert counts(db_session) == (0, 0, 0)
    assert used_points(get_tester_id(db_session)) == 0
    assert fake_gpt == []
