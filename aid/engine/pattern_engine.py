from pathlib import Path

from openpyxl import load_workbook

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXCEL_PATH = PROJECT_ROOT / "data" / "WOLF_WORKS_4608_patterns.xlsx"

SHEET_NAME = "02_유효4608패턴"

REQUIRED_METRICS = [
    "노출수",
    "클릭수",
    "CPC",
    "매체비",
    "CTR",
    "CPM",
]

OPTIONAL_METRICS = [
    "도달수",
    "빈도",
    "전환수",
    "CPA",
    "랜딩페이지 조회수",
]


def load_patterns():
    """엑셀 파일에서 광고 패턴 목록을 읽는다."""

    workbook = load_workbook(
        filename=EXCEL_PATH,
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


def find_patterns(input_directions, patterns):
    normalized_directions = {
        metric: direction
        for metric, direction in input_directions.items()
        if direction != "미포함"
    }

    normalized_optional_directions = {
        metric: input_directions[metric]
        for metric in OPTIONAL_METRICS
        if metric in input_directions
        and input_directions[metric] != "미포함"
    }

    """필수 지표 6개의 방향이 일치하는 패턴을 모두 찾는다."""

    missing_metrics = [
        metric for metric in REQUIRED_METRICS if metric not in input_directions
    ]

    if missing_metrics:
        raise ValueError(f"필수 지표가 누락되었습니다: {missing_metrics}")

    valid_directions = {"↑ 상승", "↓ 하락"}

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
            pattern["optional_directions"][metric] == direction
            for metric, direction in normalized_optional_directions.items()
        )

        if required_match and optional_match:
            matched_patterns.append(pattern)

    return matched_patterns

def main():
    patterns = load_patterns()

    print(f"읽어온 패턴 수: {len(patterns)}")

    test_directions = {
        "노출수": "↓ 하락",
        "클릭수": "↓ 하락",
        "CPC": "↓ 하락",
        "매체비": "↓ 하락",
        "CTR": "↓ 하락",
        "CPM": "↓ 하락",
        "도달수": "↓ 하락",
    }

    matches = find_patterns(test_directions, patterns)
    print(f"\n매칭된 패턴 수: {len(matches)}")

    for pattern in matches[:10]:
        print(f"\n패턴 ID: {pattern['pattern_id']}")
        print(f"진단: {pattern['diagnosis']}")
        print(f"인사이트: {pattern['insight']}")
        print(f"추천 실행 업무: {pattern['recommended_action']}")
        print("선택 지표 조건: " f"{pattern['optional_directions']}")


if __name__ == "__main__":
    main()
