import copy
import json
import logging
import re
from dataclasses import dataclass
from typing import Literal

from openai import OpenAI, OpenAIError

from aid.report.compose import format_row_values
from aid.report.compute import CellValues, to_number
from aid.report.schema import ItemTable, NoteRange, ReportMap

# 보고서 AI 의견에 쓸 재료를 엑셀 값에서 모으는 파일.
# 소재·키워드 표에서는 CPA(없으면 CTR) 기준으로 좋은 항목·나쁜 항목을 Python 규칙으로 고르고,
# 담당자 의견 칸에서는 글을 모은다. 숫자 읽기·계산·고르기는 모두 여기서 하고 GPT는 부르지 않는다.

TOP_COUNT = 3
MIN_IMPRESSIONS = 1000
MAX_NOTE_CHARS = 2000
NO_PERIOD_LABEL = "기간 표시 없음"

# 합계 행으로 보는 글자. "합계"·"총계"는 포함 여부로, "total"은 단어 단위로 찾는다.
TOTAL_KOREAN_WORDS = ("합계", "총계")
TOTAL_ENGLISH_PATTERN = re.compile(r"\btotal\b")

# 항목 표에서 읽는 원값 지표 → 엔진 지표 이름
RAW_NAMES = {
    "impressions": "노출수",
    "clicks": "클릭수",
    "cost": "매체비",
    "conversions": "전환수",
}


@dataclass(frozen=True)
class ItemRow:
    """고른 항목 하나. values는 화면·프롬프트에 쓸 표시 문자열(키는 엔진 지표 이름)."""

    name: str
    values: dict[str, str]


@dataclass(frozen=True)
class ItemSelection:
    """항목 표 하나에서 고른 결과. 정렬 기준, 좋은 항목, 나쁜 항목, 제외 개수, 기준 설명."""

    table_title: str
    period_label: str
    sort_by: Literal["cpa", "ctr"]
    top: tuple[ItemRow, ...]
    bottom: tuple[ItemRow, ...]
    excluded_count: int
    basis: str


@dataclass(frozen=True)
class NoteText:
    """담당자 의견 칸에서 모은 글."""

    title: str
    text: str


@dataclass(frozen=True)
class OpinionMaterials:
    """AI 의견에 쓸 재료 전체."""

    items: tuple[ItemSelection, ...]
    notes: tuple[NoteText, ...]

    @property
    def has_material(self) -> bool:
        """재료가 하나라도 있으면 True. 없으면 GPT를 부르지 않는다."""

        return bool(self.items or self.notes)


@dataclass(frozen=True)
class _Candidate:
    """읽은 항목 하나와 정렬 점수. 내부에서만 쓴다."""

    name: str
    raw: dict[str, float]
    score: float


def _is_total_name(name: str) -> bool:
    """항목 이름이 합계 행(합계·총계·total)인지 확인한다. "totalcare" 같은 이름은 합계가 아니다."""

    lowered = name.lower()

    if any(word in lowered for word in TOTAL_KOREAN_WORDS):
        return True

    return TOTAL_ENGLISH_PATTERN.search(lowered) is not None


def _read_rows(table: ItemTable, cells: CellValues) -> list[tuple[str, dict[str, float]]]:
    """표의 항목 행을 (이름, 원값) 목록으로 읽는다. 이름이 없거나 합계이거나 값을 못 읽는 행은 뺀다."""

    mapped = {metric: column for metric, column in table.columns.items() if metric in RAW_NAMES}
    rows = []

    for row in range(table.first_row, table.last_row + 1):
        value = cells.get(table.sheet, table.item_column, row)
        name = "" if value is None else str(value).strip()

        if not name or _is_total_name(name):
            continue

        raw = {}

        for metric, column in mapped.items():
            number = to_number(cells.get(table.sheet, column, row))

            if number is None:
                break

            raw[metric] = number
        else:
            rows.append((name, raw))

    return rows


def _divide(top: float, bottom: float) -> float | None:
    """나눗셈. 분모가 0 이하면 None."""

    return top / bottom if bottom > 0 else None


def _show(label: str, value: float | None) -> str:
    """값 하나를 표시 문자열로 만든다(compose.format_row_values 재사용). 값이 없으면 "-"."""

    return format_row_values(label, value, value, "same")[1]


def _make_values(raw: dict[str, float], sort_by: str) -> dict[str, str]:
    """항목 하나의 표시 문자열을 만든다. 매핑되지 않은 지표는 키를 만들지 않는다."""

    values = {}

    if "impressions" in raw:
        values["노출수"] = _show("노출수", raw["impressions"])

    if "clicks" in raw:
        values["클릭수"] = _show("클릭수", raw["clicks"])

    if "impressions" in raw and "clicks" in raw:
        values["CTR"] = _show("CTR", _divide(raw["clicks"], raw["impressions"]))

    if "cost" in raw and "clicks" in raw:
        values["CPC"] = _show("CPC", _divide(raw["cost"], raw["clicks"]))

    if sort_by == "cpa":
        values["전환수"] = _show("전환수", raw["conversions"])
        values["CPA"] = _show("CPA", _divide(raw["cost"], raw["conversions"]))

    return values


def _pick_candidates(
    rows: list[tuple[str, dict[str, float]]], sort_by: str
) -> tuple[list[_Candidate], int] | None:
    """정렬 기준에 쓸 수 있는 항목만 골라 (후보, 제외 개수)를 돌려준다. 기준을 쓸 수 없으면 None."""

    if not rows:
        return None

    needed = ("conversions", "cost") if sort_by == "cpa" else ("impressions", "clicks")

    if not all(metric in rows[0][1] for metric in needed):
        return None

    candidates = []

    for name, raw in rows:
        if sort_by == "cpa":
            if raw["conversions"] <= 0 or raw["cost"] <= 0:
                continue

            score = raw["cost"] / raw["conversions"]
        else:
            if raw["impressions"] < MIN_IMPRESSIONS:
                continue

            score = raw["clicks"] / raw["impressions"]

        candidates.append(_Candidate(name, raw, score))

    return candidates, len(rows) - len(candidates)


def _basis_text(sort_by: str, split: bool, count: int, excluded: int) -> str:
    """고른 기준을 사람이 읽을 문장으로 만든다."""

    label = "CPA" if sort_by == "cpa" else "CTR"

    if split:
        text = f"{label} 기준 상위 {TOP_COUNT}개·하위 {TOP_COUNT}개"
    else:
        text = f"{label} 기준 항목 {count}개 전부"

    if excluded:
        if sort_by == "cpa":
            text += f" · 전환·비용 0인 항목 {excluded}개 제외"
        else:
            text += f" · 노출 {MIN_IMPRESSIONS:,} 미만 {excluded}개 제외"

    return text


def read_item_table(table: ItemTable, cells: CellValues) -> ItemSelection | None:
    """항목 표에서 좋은 항목·나쁜 항목을 고른다. 고를 항목이 없으면 None.

    전환·비용이 있으면 CPA(낮을수록 좋음), 쓸 수 없거나 후보가 없으면
    CTR(높을수록 좋음)로 고른다.
    """

    rows = _read_rows(table, cells)
    sort_by = "cpa"
    picked = _pick_candidates(rows, "cpa")

    if picked is None or not picked[0]:
        sort_by = "ctr"
        picked = _pick_candidates(rows, "ctr")

    if picked is None or not picked[0]:
        return None

    candidates, excluded = picked
    higher_is_better = sort_by == "ctr"
    # 값이 같으면 원래 행 순서가 남도록(정렬은 순서를 지킨다) 정렬한다
    good_first = sorted(candidates, key=lambda c: c.score, reverse=higher_is_better)
    split = len(candidates) > TOP_COUNT * 2

    if split:
        worst_first = sorted(candidates, key=lambda c: c.score, reverse=not higher_is_better)
        top = good_first[:TOP_COUNT]
        bottom = worst_first[:TOP_COUNT]
    else:
        top = good_first
        bottom = []

    def to_row(candidate: _Candidate) -> ItemRow:
        """후보 하나를 표시 문자열을 가진 ItemRow로 바꾼다."""

        return ItemRow(candidate.name, _make_values(candidate.raw, sort_by))

    return ItemSelection(
        table_title=table.title,
        period_label=(table.period_label or "").strip() or NO_PERIOD_LABEL,
        sort_by=sort_by,
        top=tuple(to_row(c) for c in top),
        bottom=tuple(to_row(c) for c in bottom),
        excluded_count=excluded,
        basis=_basis_text(sort_by, split, len(candidates), excluded),
    )


def read_note(note: NoteRange, cells: CellValues) -> NoteText | None:
    """의견 칸의 글을 모은다. 빈 칸과, 병합 때문에 바로 앞 줄과 같은 줄은 한 번만 넣는다."""

    lines: list[str] = []

    for row in range(note.first_row, note.last_row + 1):
        value = cells.get(note.sheet, note.column, row)
        text = "" if value is None else str(value).strip()

        if not text or (lines and lines[-1] == text):
            continue

        lines.append(text)

    if not lines:
        return None

    text = "\n".join(lines)

    if len(text) > MAX_NOTE_CHARS:
        text = text[:MAX_NOTE_CHARS] + "…"

    return NoteText(title=note.title, text=text)


def collect_materials(report_map: ReportMap, cells: CellValues) -> OpinionMaterials:
    """보고서의 항목 표와 의견 칸에서 AI 의견 재료를 원래 순서대로 모은다."""

    items = (read_item_table(table, cells) for table in report_map.item_tables)
    notes = (read_note(note, cells) for note in report_map.notes)

    return OpinionMaterials(
        items=tuple(item for item in items if item is not None),
        notes=tuple(note for note in notes if note is not None),
    )


MAX_LINE_CHARS = 200
OPINION_LINE_RANGE = (2, 3)
SUMMARY_LINE_RANGE = (1, 3)


def _item_line(row: ItemRow) -> str:
    """항목 하나를 "- 이름: 키 값 · 키 값" 한 줄로 만든다."""

    values = " · ".join(f"{key} {value}" for key, value in row.values.items())

    return f"- {row.name}: {values}"


def _table_block(index: int, selection: ItemSelection) -> str:
    """항목 표 하나를 GPT에 줄 글 덩어리로 만든다."""

    sort_text = "CPA(낮을수록 좋음)" if selection.sort_by == "cpa" else "CTR(높을수록 좋음)"
    lines = [
        f"[표 {index}] {selection.table_title} · 기간: {selection.period_label}",
        f"정렬 기준: {sort_text}",
        f"기준: {selection.basis}",
        "좋은 항목:",
        *(_item_line(row) for row in selection.top),
    ]

    if selection.bottom:
        lines.append("나쁜 항목(가장 나쁜 것부터):")
        lines.extend(_item_line(row) for row in selection.bottom)

    return "\n".join(lines)


def build_opinion_input(materials: OpinionMaterials) -> str:
    """재료를 GPT에 줄 입력 글로 바꾼다. 표는 [표 0]부터, 의견 칸은 [의견 칸 0]부터 번호를 붙인다."""

    blocks = [_table_block(index, item) for index, item in enumerate(materials.items)]
    blocks.extend(
        f"[의견 칸 {index}] {note.title}\n{note.text}"
        for index, note in enumerate(materials.notes)
    )

    return "\n\n".join(blocks)


def _lines_schema() -> dict:
    """문자열 목록 스키마를 만든다."""

    return {"type": "array", "items": {"type": "string"}}


def _entry_schema(index_key: str) -> dict:
    """{index, lines} 객체 스키마를 만든다. 모든 키가 필수이고 다른 키는 받지 않는다."""

    properties = {index_key: {"type": "integer"}, "lines": _lines_schema()}

    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


_OPINION_PROPERTIES = {
    "opinions": {"type": "array", "items": _entry_schema("table_index")},
    "note_summaries": {"type": "array", "items": _entry_schema("note_index")},
}

# GPT 출력 JSON 스키마(strict)
OPINION_SCHEMA = {
    "type": "object",
    "properties": _OPINION_PROPERTIES,
    "required": list(_OPINION_PROPERTIES),
    "additionalProperties": False,
}


@dataclass(frozen=True)
class TableOpinion:
    """표 하나에 대한 참고 의견 줄들."""

    table_index: int
    lines: tuple[str, ...]


@dataclass(frozen=True)
class NoteSummary:
    """의견 칸 하나에 대한 정리 줄들."""

    note_index: int
    lines: tuple[str, ...]


@dataclass(frozen=True)
class OpinionResult:
    """검사를 통과한 GPT 출력. index 오름차순."""

    opinions: tuple[TableOpinion, ...]
    note_summaries: tuple[NoteSummary, ...]


def _check_object(value: object, keys: tuple[str, ...], path: str) -> dict:
    """객체이고 키가 정확히 keys인지 확인한다. 아니면 ValueError."""

    if not isinstance(value, dict):
        raise ValueError(f"{path}: 객체여야 해요")

    for key in keys:
        if key not in value:
            raise ValueError(f"{path}: {key} 키가 없어요")

    for key in value:
        if key not in keys:
            raise ValueError(f"{path}: 모르는 키 {key}가 있어요")

    return value


def _read_lines(value: object, path: str, low: int, high: int) -> tuple[str, ...]:
    """줄 목록을 검사하고 strip한 줄들을 돌려준다. 개수·빈 줄·길이를 확인한다."""

    if not isinstance(value, list):
        raise ValueError(f"{path}: 목록이어야 해요")

    if not low <= len(value) <= high:
        raise ValueError(f"{path}: 줄은 {low}~{high}개여야 해요")

    lines = []

    for position, line in enumerate(value):
        if not isinstance(line, str):
            raise ValueError(f"{path}[{position}]: 문자열이어야 해요")

        text = line.strip()

        if not text:
            raise ValueError(f"{path}[{position}]: 빈 줄이에요")

        if len(text) > MAX_LINE_CHARS:
            raise ValueError(f"{path}[{position}]: {MAX_LINE_CHARS}자를 넘어요")

        lines.append(text)

    return tuple(lines)


def _read_entries(
    data: dict, key: str, index_key: str, count: int, line_range: tuple[int, int]
) -> list[tuple[int, tuple[str, ...]]]:
    """{index, lines} 목록을 검사해 index 오름차순 (index, 줄들)로 돌려준다."""

    entries = data[key]

    if not isinstance(entries, list):
        raise ValueError(f"{key}: 목록이어야 해요")

    found: dict[int, tuple[str, ...]] = {}

    for position, entry in enumerate(entries):
        path = f"{key}[{position}]"
        entry = _check_object(entry, (index_key, "lines"), path)
        index = entry[index_key]

        if not isinstance(index, int) or isinstance(index, bool):
            raise ValueError(f"{path}.{index_key}: 정수여야 해요")

        if not 0 <= index < count:
            raise ValueError(f"{path}.{index_key}: 없는 index예요")

        if index in found:
            raise ValueError(f"{path}.{index_key}: 같은 index가 두 번 있어요")

        found[index] = _read_lines(entry["lines"], f"{path}.lines", *line_range)

    if len(found) != count:
        raise ValueError(f"{key}: 빠진 index가 있어요")

    return sorted(found.items())


def parse_opinion(data: object, materials: OpinionMaterials) -> OpinionResult:
    """GPT 출력(JSON을 읽은 값)을 검사해 OpinionResult로 만든다. 문제가 있으면 ValueError("경로: 이유")."""

    root = _check_object(data, ("opinions", "note_summaries"), "result")
    opinions = _read_entries(
        root, "opinions", "table_index", len(materials.items), OPINION_LINE_RANGE
    )
    summaries = _read_entries(
        root, "note_summaries", "note_index", len(materials.notes), SUMMARY_LINE_RANGE
    )

    return OpinionResult(
        opinions=tuple(TableOpinion(index, lines) for index, lines in opinions),
        note_summaries=tuple(NoteSummary(index, lines) for index, lines in summaries),
    )


logger = logging.getLogger(__name__)

OPINION_MODEL = "gpt-6-luna"
OPINION_REASONING = "low"
OPINION_PROMPT = """너는 광고 보고서를 읽고 참고 의견을 쓰는 도우미야.
입력은 서비스가 보고서에서 골라 계산한 숫자([표 N])와 보고서 담당자가 쓴 글([의견 칸 N])이야.

[참고 의견: opinions]
- 입력의 [표 N]마다 하나씩 쓰고 table_index는 N이야.
- lines는 2~3줄이고, 한 줄에 한 문장씩 "~해요"체로 써.
- 입력에 적힌 항목 이름과 숫자만 써. 평균, 합계, 차이, 배수처럼 입력에 없는 숫자를 새로 계산하거나 만들지 마.
- 좋은 항목과 나쁜 항목이 어떻게 다른지 짚고, 검토해 볼 만한 일을 하나 제안해. "검토해 볼 만해요"처럼 단정하지 않게 써.
- 전환수가 1~2건처럼 적은 항목을 말할 때는 표본이 적어 참고만 할 만하다는 점도 함께 말해.
- 표마다 기간이 다를 수 있으니 다른 표나 다른 기간과 비교하지 마.
- 기준 줄에서 제외된 항목에 대해서는 말하지 마.
- "패턴", "진단 유형" 같은 말은 쓰지 마. 이 의견은 패턴표를 쓰지 않은 참고 의견이야.

[담당자 의견 정리: note_summaries]
- 입력의 [의견 칸 N]마다 하나씩 쓰고 note_index는 N이야.
- lines는 1~3줄이고, 담당자가 쓴 내용만 짧게 정리해. 네 판단이나 제안을 더하지 마.
- 숫자와 이름은 글에 적힌 그대로 옮겨.

[출력]
- 입력에 있는 index를 빠짐없이 한 번씩만 써. 입력에 [표 N]이 없으면 opinions는 빈 목록, [의견 칸 N]이 없으면 note_summaries는 빈 목록이야.
- 한 줄은 200자를 넘기지 마."""


def generate_opinions(materials: OpinionMaterials) -> OpinionResult | None:
    """재료로 GPT 참고 의견을 만든다. 재료가 없으면 GPT를 부르지 않고 빈 결과를 돌려준다.
    호출이 실패하거나 답이 형식에 맞지 않으면 예외 대신 None을 돌려주고 다시 요청하지 않는다."""

    if not materials.has_material:
        return OpinionResult((), ())

    client = OpenAI()

    try:
        response = client.responses.create(
            model=OPINION_MODEL,
            instructions=OPINION_PROMPT,
            input="아래 재료로 참고 의견과 담당자 의견 정리를 만들어.\n\n"
            + build_opinion_input(materials),
            text={
                "format": {
                    "type": "json_schema",
                    "name": "opinion",
                    "strict": True,
                    "schema": OPINION_SCHEMA,
                }
            },
            reasoning={"effort": OPINION_REASONING},
            store=False,
        )
        data = json.loads(response.output_text)

        return parse_opinion(data, materials)
    except OpenAIError as error:
        logger.warning("AI 의견 GPT 호출 실패: %s", type(error).__name__)

        return None
    except ValueError as error:
        logger.warning("AI 의견 GPT 답 검사 실패: %s", error)

        return None


def attach_opinions(
    payload: dict, materials: OpinionMaterials, result: OpinionResult | None
) -> dict:
    """보고서 payload에 AI 의견(aiOpinion)과 담당자 의견 정리(managerNote)를 붙인 새 dict를 돌려준다.
    원래 payload는 바꾸지 않는다. 재료가 없으면 none, GPT가 실패했으면(result가 None) failed,
    성공이면 ok다. 실패해도 담당자 의견 원문은 그대로 남긴다."""

    new_payload = copy.deepcopy(payload)

    if not materials.items:
        ai_opinion = {"status": "none", "items": []}
    elif result is None:
        ai_opinion = {"status": "failed", "items": []}
    else:
        by_table = {op.table_index: op for op in result.opinions}
        ai_opinion = {
            "status": "ok",
            "items": [
                {
                    "tableTitle": selection.table_title,
                    "periodLabel": selection.period_label,
                    "basis": selection.basis,
                    "lines": list(by_table[index].lines),
                }
                for index, selection in enumerate(materials.items)
            ],
        }

    if not materials.notes:
        manager_note = {"status": "none", "notes": []}
    elif result is None:
        manager_note = {
            "status": "failed",
            "notes": [
                {"title": note.title, "summary": None, "original": note.text}
                for note in materials.notes
            ],
        }
    else:
        by_note = {s.note_index: s for s in result.note_summaries}
        manager_note = {
            "status": "ok",
            "notes": [
                {
                    "title": note.title,
                    "summary": list(by_note[index].lines),
                    "original": note.text,
                }
                for index, note in enumerate(materials.notes)
            ],
        }

    new_payload["counts"]["aiOpinion"] = len(ai_opinion["items"])
    new_payload["aiOpinion"] = ai_opinion
    new_payload["managerNote"] = manager_note

    return new_payload
