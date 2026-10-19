import csv

# CSV 파일 읽기 함수 정의
def read_csv(file_path):
    with open(file_path, "r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader)

# CSV 파일 읽기 테스트 함수
def test_csv_read():
    rows = read_csv("data/ads.csv")

    for row in rows:
        data = convert_row_to_numbers(row)

        print(f"\n{data['campaign_name']}")

        # 입력값 검증
        error_messages = validate_inputs(
            data["impressions"],
            data["clicks"],
            data["ad_cost"],
            data["conversions"]
        )

        if error_messages is not None:
            for message in error_messages:
                print(f"입력값 오류: {message}")
            continue

        # 광고 성과 지표 계산
        ctr = calculate_ctr(data["clicks"], data["impressions"])
        cpc = calculate_cpc(data["ad_cost"], data["clicks"])
        cvr = calculate_cvr(data["conversions"], data["clicks"])
        cpa = calculate_cpa(data["ad_cost"], data["conversions"])

        #분석 결과 출력
        print_metric(
            "클릭률(CTR)", ctr, "%",
            "클릭률(CTR)을 계산할 수 없습니다. 노출 수가 0입니다.",
            ".2f"
        )

        print_metric(
            "클릭당 비용(CPC)", cpc, "원",
            "클릭당 비용(CPC)을 계산할 수 없습니다. 클릭 수가 0입니다.",
            ",.0f"
        )

        print_metric(
            "전환율(CVR)", cvr, "%",
            "전환율(CVR)을 계산할 수 없습니다. 클릭 수가 0입니다.",
            ".2f"
        )

        print_metric(
            "전환당 비용(CPA)", cpa, "원",
            "전환당 비용(CPA)을 계산할 수 없습니다. 전환 수가 0입니다.",
            ",.0f"
        )

# CSV 행의 숫자 데이터 변환 함수
def convert_row_to_numbers(row):
    return {
        "campaign_name": row["campaign_name"],
        "impressions": int(row["impressions"]),
        "clicks": int(row["clicks"]),
        "ad_cost": int(row["ad_cost"]),
        "conversions": int(row["conversions"])
    }

# 클릭률(CTR) 계산 함수 정의
def calculate_ctr(clicks, impressions):  
    if impressions > 0:
        return clicks / impressions * 100
    else:
        return None

# 클릭당 비용(CPC) 계산 함수 정의
def calculate_cpc(ad_cost, clicks):
    if clicks > 0:
        return ad_cost / clicks
    else:
        return None

# 전환율(CVR) 계산 함수 정의
def calculate_cvr(conversions, clicks):
    if clicks > 0:
        return conversions / clicks * 100
    else:
        return None

# 전환당 비용(CPA) 계산 함수 정의
def calculate_cpa(ad_cost, conversions):
    if conversions > 0:
        return ad_cost / conversions
    else:
        return None

# 정수 입력 함수 정의
def get_integer_input(prompt):
    while True:
        try:
            value = int(input(prompt))
            if value < 0:
                print("유효한 정수를 입력하세요. (0 이상의 값)")
            else:
                return value
        except ValueError:
            print("유효한 정수를 입력하세요.")

# 결과 출력 함수 정의
def print_metric(name, value, unit, unavailable_message, format_spec):
    if value is None:
        print(unavailable_message)
    else:
        print(f"{name}: {format(value, format_spec)}{unit}")

# 입력값 검증 함수 정의
def validate_inputs(impressions, clicks, ad_cost, conversions):
    errors = []

    if impressions < 0 or clicks < 0 or ad_cost < 0 or conversions < 0:
        errors.append("모든 입력값은 0 이상의 정수여야 합니다.")
    
    if impressions == 0:
        errors.append("광고 노출 수가 0이면 클릭률(CTR)을 계산할 수 없습니다.")
    
    if clicks > impressions:
        errors.append("광고 클릭 수는 광고 노출 수보다 클 수 없습니다.")
    
    if conversions > clicks:
        errors.append("전환 수는 광고 클릭 수보다 클 수 없습니다.")

    if errors:
        return errors
    else:
        return None

def main():
    print("광고 성과 분석 프로그램을 시작합니다.")

    # 광고 데이터 입력받기
    impressions = get_integer_input("광고 노출 수를 입력하세요: ")
    clicks = get_integer_input("광고 클릭 수를 입력하세요: ")
    ad_cost = get_integer_input("광고 비용을 입력하세요 (원): ")
    conversions = get_integer_input("전환 수를 입력하세요: ")

    # 입력값 검증하기
    if (error_messages := validate_inputs(impressions, clicks, ad_cost, conversions)) is not None:
        for message in error_messages:
            print(f"입력값 오류: {message}")

    else:
        # 클릭률(CTR) 계산하기
        ctr = calculate_ctr(clicks, impressions)

        # 클릭당 비용(CPC) 계산하기
        cpc = calculate_cpc(ad_cost, clicks)

        # 전환율(CVR) 계산하기
        cvr = calculate_cvr(conversions, clicks)

        # 전환당 비용(CPA) 계산하기
        cpa = calculate_cpa(ad_cost, conversions)

        # 분석 결과 출력하기
        print("\n===== 광고 성과 분석 결과 =====")

        print_metric(
            "클릭률(CTR)",
            ctr,
            "%",
            "클릭률(CTR)을 계산할 수 없습니다. 노출 수가 0입니다.",
            ".2f"
        )

        print_metric(
            "클릭당 비용(CPC)",
            cpc,
            "원",
            "클릭당 비용(CPC)을 계산할 수 없습니다. 클릭 수가 0입니다.",
            ",.0f"
        )

        print_metric(
            "전환율(CVR)",
            cvr,
            "%",
            "전환율(CVR)을 계산할 수 없습니다. 클릭 수가 0입니다.",
            ".2f"
        )

        print_metric(
            "전환당 비용(CPA)",
            cpa,
            "원",
            "전환당 비용(CPA)을 계산할 수 없습니다. 전환 수가 0입니다.",
            ",.0f"
        )

if __name__ == "__main__":
    test_csv_read()
