def calculate_ctr(clicks, impressions):
    """클릭률(CTR)을 계산합니다."""
    if impressions == 0:
        return None

    return clicks / impressions

def calculate_cpc(ad_cost, clicks):
    """클릭당 비용(CPC)을 계산합니다."""
    if clicks == 0:
        return None

    return ad_cost / clicks

def calculate_cvr(conversions, clicks):
    """전환율(CVR)을 계산합니다."""
    if clicks == 0:
        return None

    return conversions / clicks

def calculate_cpa(ad_cost, conversions):
    """전환당 비용(CPA)을 계산합니다."""
    if conversions == 0:
        return None

    return ad_cost / conversions

if __name__ == "__main__":
    # 실제 추출 데이터와 같은 형태의 테스트 데이터
    media = {
        "media": "네이버 파워링크",
        "impressions": 102158,
        "clicks": 548,
        "ad_cost": 3662461,
        "conversions": 14,
    }

    ctr = calculate_ctr(media["clicks"], media["impressions"])
    cpc = calculate_cpc(media["ad_cost"], media["clicks"])
    cvr = calculate_cvr(media["conversions"], media["clicks"])
    cpa = calculate_cpa(media["ad_cost"], media["conversions"])

    print(f"매체명: {media['media']}")
    print(f"CTR: {ctr:.2%}" if ctr is not None else "CTR: 계산 불가")
    print(f"CPC: {cpc:,.2f}원" if cpc is not None else "CPC: 계산 불가")
    print(f"CVR: {cvr:.2%}" if cvr is not None else "CVR: 계산 불가")
    print(f"CPA: {cpa:,.2f}원" if cpa is not None else "CPA: 계산 불가")