"""수급 순위 목록에 종목별 뉴스 신호(언급량·추이)를 별도 항목으로 붙입니다.

뉴스와 수급을 하나의 점수로 합산하지 않는다 — 수급 상위 목록은 KIS 순위와
일별 집계 금액만 쓰고, 뉴스는 참고용 부가 신호(건수 + 최근 추이)로만 나란히 표시한다.
"""


def attach_news_signal(candidates: list[dict], news_by_code: dict[str, dict]) -> list[dict]:
    """candidates(수급 랭킹 레코드)에 news_by_code[code]의 news_count/news_trend를 덧붙인다."""
    result = []
    for row in candidates:
        signal = news_by_code.get(row['code'], {'news_count': 0, 'news_trend': []})
        result.append({**row, **signal})
    return result

