import os

from pathlib import Path
from openpyxl import load_workbook
from functools import lru_cache
from io import BytesIO

from aid.engine.metrics import REQUIRED_METRICS, OPTIONAL_METRICS
from aid.engine.direction import UP, DOWN, NOT_INCLUDED
from aid.engine.pattern_crypto import decrypt_bytes


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXCEL_PATH = PROJECT_ROOT / "data" / "WOLF_WORKS_4608_patterns.xlsx"

SHEET_NAME = "02_유효4608패턴"
EXCEL_PATH = PROJECT_ROOT / "data" / "WOLF_WORKS_4608_patterns.xlsx"
ENCRYPTED_PATH = PROJECT_ROOT / "encrypted" / "patterns.enc"

def validate_patterns(patterns):
    """패턴표를 점검하고 문제 목록을 반환한다. 정상이면 빈 리스트."""

    problems = []
    required_values = {UP, DOWN}
    optional_values = required_values | {NOT_INCLUDED}
    seen_keys = {}

    for p in patterns:
        key = (
            tuple(p["required_directions"][m] for m in REQUIRED_METRICS),
            tuple(p["optional_directions"][m] for m in OPTIONAL_METRICS),
        )
        if key in seen_keys:
            problems.append(f"{p['pattern_id']}: {seen_keys[key]}와 조건이 중복")
        else:
            seen_keys[key] = p["pattern_id"]

        actual_count = sum(
            1 for v in p["optional_directions"].values() if v != NOT_INCLUDED
        )
        if p["selected_metric_count"] != actual_count:
            problems.append(
                f"{p['pattern_id']}: 선택지표 수 {p['selected_metric_count']} (실제 {actual_count})"
            )

        if any(v not in required_values for v in p["required_directions"].values()):
            problems.append(f"{p['pattern_id']}: 필수 지표에 허용되지 않은 값")

        if any(v not in optional_values for v in p["optional_directions"].values()):
            problems.append(f"{p['pattern_id']}: 선택 지표에 허용되지 않은 값")

    return problems


def load_patterns(encrypted_path=ENCRYPTED_PATH, key=None):
    """암호화된 패턴 파일을 메모리에서 복호화해 광고 패턴 목록을 읽는다."""

    if key is None:
        key = os.getenv("PATTERN_KEY")

    if not key:
        raise RuntimeError("PATTERN_KEY가 설정되지 않음")

    data = decrypt_bytes(Path(encrypted_path).read_bytes(), key)

    workbook = load_workbook(
        filename=BytesIO(data),
        read_only=True,
        data_only=True,
    )

    try:
        sheet = workbook[SHEET_NAME]
        rows = sheet.iter_rows(values_only=True)

        headers = next(rows)

        # 열 제목과 열 위치를 연결한다.
        column_indexes = {
            header: index for index, header in enumerate(headers) if header is not None
        }

        required_headers = [
            "패턴ID",
            *REQUIRED_METRICS,
            *OPTIONAL_METRICS,
            "선택지표 수",
            "진단 유형",
            "인사이트(가설)",
            "AE 추천 실행 업무",
            "검증 지표",
        ]

        missing_headers = [
            header for header in required_headers if header not in column_indexes
        ]

        if missing_headers:
            raise ValueError(f"엑셀에 필요한 열이 없습니다: {missing_headers}")

        patterns = []

        for row in rows:
            pattern_id = row[column_indexes["패턴ID"]]

            # 빈 행은 건너뛴다.
            if not pattern_id:
                continue

            required_directions = {
                metric: row[column_indexes[metric]] for metric in REQUIRED_METRICS
            }

            optional_directions = {
                metric: row[column_indexes[metric]] for metric in OPTIONAL_METRICS
            }

            pattern = {
                "pattern_id": pattern_id,
                "required_directions": required_directions,
                "optional_directions": optional_directions,
                "selected_metric_count": row[column_indexes["선택지표 수"]],
                "diagnosis": row[column_indexes["진단 유형"]],
                "insight": row[column_indexes["인사이트(가설)"]],
                "recommended_action": row[column_indexes["AE 추천 실행 업무"]],
                "validation_metric": row[column_indexes["검증 지표"]],
            }

            patterns.append(pattern)

        return patterns

    finally:
        workbook.close()


@lru_cache
def get_patterns():
    """패턴표를 처음 한 번만 읽고, 그 다음부터는 읽어 둔 목록을 돌려준다"""
    return load_patterns()


def find_patterns(input_directions, patterns):
    """필수 지표 6개의 방향이 일치하는 패턴을 모두 찾는다."""

    missing_metrics = [
        metric for metric in REQUIRED_METRICS if metric not in input_directions
    ]

    if missing_metrics:
        raise ValueError(f"필수 지표가 누락되었습니다: {missing_metrics}")

    valid_directions = {UP, DOWN}

    invalid_metrics = {
        metric: input_directions[metric]
        for metric in REQUIRED_METRICS
        if input_directions[metric] not in valid_directions
    }

    if invalid_metrics:
        raise ValueError(
            f"지표 방향은 '↑ 상승' 또는 '↓ 하락'이어야 합니다: " f"{invalid_metrics}"
        )

    matched_patterns = []

    for pattern in patterns:
        required_match = all(
            pattern["required_directions"][metric]
            == input_directions[metric]
            for metric in REQUIRED_METRICS
        )

        optional_match = all(
            pattern["optional_directions"][metric]
            == input_directions.get(metric, NOT_INCLUDED)
            for metric in OPTIONAL_METRICS
        )

        if required_match and optional_match:
            matched_patterns.append(pattern)

    return matched_patterns


def diagnose(input_directions, patterns):
    """입력 방향을 진단해 상태값(matched / insufficient / no_match)을 반환한다."""

    missing_metrics = [
        metric for metric in REQUIRED_METRICS if metric not in input_directions
    ]

    if missing_metrics:
        return {"status": "insufficient", "missing_metrics": missing_metrics}

    matches = find_patterns(input_directions, patterns)

    if len(matches) > 1:
        raise RuntimeError(
            f"패턴표에 중복된 패턴이 있습니다: {[p['pattern_id'] for p in matches]}"
        )

    if not matches:
        return {"status": "no_match", "input": dict(input_directions)}

    return {"status": "matched", "pattern": matches[0]}
