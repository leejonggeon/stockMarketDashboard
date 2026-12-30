"""수급 + 뉴스 언급량을 정규화해 종목별 "관심도 점수"를 계산합니다."""
import pandas as pd


def _percentile_rank(series: pd.Series) -> pd.Series:
    """값이 클수록 1.0에 가까운 0~1 백분위 순위. 종목 수가 1개 이하면 전부 0.5."""
    if len(series) <= 1 or series.nunique() <= 1:
        return pd.Series(0.5, index=series.index)
    return series.rank(pct=True)


def compute_attention_scores(rows: list[dict], periods: dict[str, int]) -> dict[str, list[dict]]:
    """종목별 raw 데이터(news_count_*, net_buy_*)로부터 기간별 관심도 점수 랭킹을 만든다.

    관심도 점수 = 0.5 * 뉴스 언급량 백분위 순위 + 0.5 * 순매수 금액 백분위 순위.
    두 축 다 "시장이 주목하는 정도"의 다른 측면(화제성 vs 실제 자금 유입)이라 동일 가중치로 합산한다.
    """
    df = pd.DataFrame(rows)
    result = {}
    for label in periods:
        news_col, flow_col = f'news_count_{label}', f'net_buy_{label}'
        news_rank = _percentile_rank(df[news_col])
        flow_rank = _percentile_rank(df[flow_col])
        score = 0.5 * news_rank + 0.5 * flow_rank

        period_df = df[['code', 'name', news_col, flow_col]].copy()
        period_df['score'] = score
        period_df = period_df.rename(columns={news_col: 'news_count', flow_col: 'net_buy'})
        period_df = period_df.sort_values('score', ascending=False)
        result[label] = period_df.to_dict(orient='records')
    return result
