import argparse
import dataclasses
import json
import logging
import os
import sys
import time
from datetime import date

from dotenv import load_dotenv

from aid.report.compute import UnitMetrics, UnitSkipped, analyze_report
from aid.report.opinion import (
    OpinionMaterials,
    OpinionResult,
    collect_materials,
    generate_opinions,
)
from aid.report.reader import ReportReadError
from aid.report.router import READERS, UNSUPPORTED_FILE_MESSAGE
from aid.report.structure import (
    STRUCTURE_REASONING,
    ReportStructureError,
    interpret_structure,
)

# 엑셀·PDF 보고서 한 개로 "읽기 → GPT 표 위치 지도 → 단위별 지표 계산"을 직접 돌려 보는 확인용 스크립트.
# 실제 OpenAI를 호출한다. 사용법(AID 루트에서): python -m aid.scripts.try_report <xlsx 또는 pdf 경로> [--reasoning low|medium|high]


def print_unit(unit: UnitMetrics | UnitSkipped) -> None:
    """단위 하나의 계산 결과(또는 진단하지 못한 이유)를 화면에 보여 준다."""

    if isinstance(unit, UnitSkipped):
        print(f"- [진단 못함] {unit.name} ({unit.level}): {unit.reason}")
        return

    print(f"- {unit.name} ({unit.level}) / {unit.prev_label} → {unit.curr_label}")
    print(f"  기간 안내: {unit.period_note}")

    for row in unit.rows:
        print(
            f"  {row.label}: 이전 {row.prev} / 이번 {row.curr} / 방향 {row.direction}"
            f" / 계산값 {row.computed} / 진단 포함 {row.included}"
        )

    print(f"  안내: {list(unit.notices)}")
    print(f"  검증: {unit.verification}")


def print_materials(materials: OpinionMaterials) -> None:
    """AI 의견 재료(표마다 고른 항목, 의견 칸 글 앞 200자)를 화면에 보여 준다."""

    print("== AI 의견 재료 ==")

    for index, selection in enumerate(materials.items):
        print(f"- [표 {index}] {selection.table_title} / {selection.period_label}")
        print(f"  기준: {selection.basis}")

        for label, rows in (("top", selection.top), ("bottom", selection.bottom)):
            for row in rows:
                print(f"  {label}: {row.name} {row.values}")

    for index, note in enumerate(materials.notes):
        print(f"- [의견 칸 {index}] {note.title}: {note.text[:200]}")


def print_opinion_result(
    materials: OpinionMaterials, result: OpinionResult | None
) -> None:
    """GPT가 만든 표 참고 의견 결과를 보여 준다. 실패(None)나 표 재료 없음도 구분해 알려 준다."""

    print("== AI 의견 결과 ==")

    if not materials.items:
        print("표 재료 없음 - 호출 안 함")
        return

    if result is None:
        print("GPT 실패")
        return

    for opinion in result.opinions:
        print(f"- [표 {opinion.table_index}]")
        for line in opinion.lines:
            print(f"  {line}")


def main() -> None:
    """엑셀·PDF 파일을 읽어 표 위치 지도와 단위별 지표 결과를 차례로 출력한다."""

    parser = argparse.ArgumentParser(description="보고서 구조 해석을 직접 확인한다")
    parser.add_argument("path", help="확인할 .xlsx 또는 .pdf 파일 경로")
    parser.add_argument(
        "--reasoning",
        choices=["low", "medium", "high"],
        default=STRUCTURE_REASONING,
    )
    args = parser.parse_args()

    load_dotenv()
    logging.basicConfig(level=logging.INFO)

    reader = READERS.get(os.path.splitext(args.path)[1].lower())
    if reader is None:
        print(UNSUPPORTED_FILE_MESSAGE)
        sys.exit(1)

    with open(args.path, "rb") as file:
        data = file.read()

    start = time.perf_counter()

    try:
        workbook = reader(data)
        read_done = time.perf_counter()
        print(f"== 좌표 텍스트 글자 수: {len(workbook.to_text())}")
        report_map = interpret_structure(workbook, args.reasoning)
        structure_done = time.perf_counter()
    except (ReportReadError, ReportStructureError) as error:
        print(error)
        sys.exit(1)

    print("== ReportMap")
    print(json.dumps(dataclasses.asdict(report_map), ensure_ascii=False, indent=2))

    print("== 단위별 결과")

    units = list(analyze_report(report_map, workbook, date.today()))
    analyze_done = time.perf_counter()

    for unit in units:
        print_unit(unit)

    materials_start = time.perf_counter()
    materials = collect_materials(report_map, workbook)
    materials_done = time.perf_counter()
    print_materials(materials)

    result = None
    gpt_seconds = 0.0

    if materials.items:
        gpt_start = time.perf_counter()
        result = generate_opinions(materials)
        gpt_seconds = time.perf_counter() - gpt_start

    print_opinion_result(materials, result)

    print("== 걸린 시간 ==")
    print(f"읽기: {read_done - start:.1f}초")
    print(f"구조 해석: {structure_done - read_done:.1f}초")
    print(f"계산·진단: {analyze_done - structure_done:.1f}초")
    print(f"의견 재료: {materials_done - materials_start:.1f}초")
    if materials.has_material:
        print(f"의견 GPT: {gpt_seconds:.1f}초")
    else:
        print("의견 GPT: 0.0 (호출 안 함)")
    print(f"전체: {time.perf_counter() - start:.1f}초")


if __name__ == "__main__":
    main()
