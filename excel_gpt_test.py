import json
import os

from dotenv import load_dotenv
from openai import OpenAI
from openpyxl import load_workbook

# 1. 환경변수와 OpenAI API 클라이언트 설정
load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise ValueError("OPENAI_API_KEY가 설정되지 않았습니다. .env 파일을 확인하세요.")

client = OpenAI(api_key=api_key)


# 2. 엑셀 파일 읽기
def read_excel(file_path):
    workbook = load_workbook(filename=file_path, read_only=True, data_only=True)

    try:
        worksheet = workbook.active
        output_lines = []

        # 첫 실험에서는 이미 확인한 51~59행만 읽기
        for row in worksheet.iter_rows(min_row=51, max_row=59, values_only=False):
            cells = []

            for cell in row:
                if cell.value is not None:
                    cells.append(f"{cell.coordinate}: {cell.value}")

            if cells:
                output_lines.append(" | ".join(cells))

        return "\n".join(output_lines)

    finally:
        workbook.close()


# 3. 엑셀 데이터를 GPT에 전달
def extract_ad_data(report_data):
    prompt = f"""
당신은 마케팅 광고 보고서의 데이터 추출 담당자입니다.

아래 원본 데이터에서 광고 매체별 성과 데이터를 추출하세요.

규칙:
1. 원본에 있는 데이터만 사용하세요.
2. 광고 매체 이름과 지표 값을 연결하세요.
3. 노출, 클릭, CTR, CPC, 광고비, 전환수, CPA를 추출하세요.
4. 원본에 없는 값을 추측하거나 계산해서 채우지 마세요.
5. 0은 원본에 기록된 실제 숫자이므로 그대로 유지하세요.
6. 각 데이터의 출처 셀 좌표를 함께 기록하세요.
7. Sub total과 Grand Total은 개별 매체 데이터와 구분하세요.
8. 결과는 JSON 형식으로 반환하세요.

반환 형식 예시:
{{
  "media_data": [
    {{
      "media": "네이버 파워링크",
      "impressions": 102158,
      "clicks": 548,
      "ctr": 0.005364,
      "cpc": 6683.32,
      "ad_cost": 3662461,
      "conversions": 14,
      "cpa": 261604.36,
      "source_cells": {{
        "media": "F52",
        "impressions": "G52",
        "clicks": "H52"
      }}
    }}
  ]
}}

source_cells에는 실제로 참고한 셀 좌표를 기록하세요.
위 JSON은 형식 예시이며, 예시의 값이나 매체만 반환하지 말고 아래 원본 전체를 분석하세요.

원본 데이터:
{report_data}
"""
    response = client.responses.create(model="gpt-5.4-mini", input=prompt)

    return response.output_text


# 4. 실행
if __name__ == "__main__":
    report_data = read_excel("data/sample_report.xlsx")

    print("===== GPT에 전달할 원본 데이터 =====")
    print(report_data)

    print("\n===== GPT 추출 결과 =====")
    result = extract_ad_data(report_data)
    print(result)

    # GPT 응답의 JSON 문자열을 Python 자료형으로 반환
    try:
        data = json.loads(result)

        # 추출된 데이터의 기본 구조 확인
        media_data = data["media_data"]
        print("\n===== 추출 데이터 검증 ======")
        print("매체 데이터 개수:", len(media_data))

        for media in media_data:
            print(
                f"매체명: {media['media']}, "
                f"노출: {media['impressions']}, "
                f"클릭: {media['clicks']}, "
                f"광고비: {media['ad_cost']}"
            )

    except json.JSONDecodeError as error:
        print("JSON 변환에 실패했습니다.")
        print(error)
        print("GPT 원본 응답:")
        print(result)
        raise

    print("\n===== 변환 결과 확인 =====")
    print("데이터 자료형:", type(data).__name__)
    print("최상위 키:", list(data.keys()))

    print("\n===== 광고 매체별 데이터 =====")
    for media in data["media_data"]:
        print(f"매체: {media['media']}")
        print(f"노출: {media['impressions']:,}")
        print(f"클릭: {media['clicks']:,}")
        print(f"CTR: {media['ctr']}")
        print(f"전환수: {media['conversions']:,}")
        print("-" * 30)
