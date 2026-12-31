"""관심 종목 대시보드 데이터를 생성하는 메인 엔트리포인트.

실행 순서:
    1. KIS 장중 가집계에서 시장별 외국인·기관 순매수·순매도 상위 30개 조회
  2. 금액을 일별 집계로 바꾸고 매매 방향이 반대인 종목은 순위에서 제외
  3. 추출된 종목별로 뉴스 언급량(건수)+최근 추이를 네이버 뉴스 API로 수집
     (점수로 합산하지 않고 별도 항목으로 그대로 표시)
  4. 동시 순매수·순매도 종목에서 체크할 종목 카드를 규칙으로 선정
  5. docs/data.json 에 기록 (GitHub Pages가 그대로 서빙)
  6. 신규 진입 비교용으로 거래일별 Top 30 종목코드를 data/top30_history.jsonl 에 저장
  7. 신호가 나온 종목과 이후 수익률을 data/signal_history.jsonl 에 저장

사용 예:
    python -m src.build_dashboard
"""
import json
import sys
from datetime import date, datetime, time
from pathlib import Path

from src.collectors.investor_flow import (
    fetch_daily_volumes, fetch_flow_ranking, fetch_investor_days, fetch_opinions, fetch_weekly_bars,
)
from src.collectors.news import (
    fetch_google_dates, fetch_news_articles, is_capped, summarize_dates, trend_window_start,
)
from src.config import FLOW_RANK_GROUPS, MARKET_CODES, NEWS_GOOGLE_MAX_RESULTS, NEWS_NAVER_MAX_RESULTS
from src.daily_flow import apply_daily_flow
from src.highlights import build_highlights, guarded
from src.price_signal import price_signals
from src.scoring import attach_news_signal
from src.signal_history import track_signals
from src.top30_history import load_history, mark_new_entries, record_lists
from src.volume import KST, closed_bar_cutoff, volume_signal

DOCS_DIR = Path(__file__).resolve().parent.parent / 'docs'


def _flow_trade_date(now: datetime) -> str | None:
    """가집계가 속한 거래일. 개장 후 첫 집계 전이거나 확인할 수 없으면 None."""
    try:
        bars = fetch_daily_volumes('005930', now.date())
    except Exception as exc:
        print(f'[경고] 수급 거래일 확인 실패: {type(exc).__name__}', file=sys.stderr)
        return None
    days = [r['stck_bsop_date'] for r in bars if str(r.get('acml_vol', '')).strip().strip('0')]
    if not days:
        return None
    latest = datetime.strptime(max(days), '%Y%m%d').date()
    if latest == now.date() and now.time() < time(10, 10):
        return None
    return latest.isoformat()


def _collect_news_signal(name: str, end: str) -> tuple[dict, list[dict] | None]:
    signal = {}
    articles = None
    since = trend_window_start(end)

    def naver_dates(query: str) -> list:
        nonlocal articles
        articles = fetch_news_articles(query, since=since)
        return [article['stamp'] for article in articles]

    sources = [
        ('news', naver_dates, NEWS_NAVER_MAX_RESULTS),
        ('google_news', fetch_google_dates, NEWS_GOOGLE_MAX_RESULTS),
    ]
    for prefix, fetch, limit in sources:
        try:
            dates = fetch(name)
            count, trend = summarize_dates(dates, end)
            capped = is_capped(dates, end, limit)
        except Exception as exc:
            print(f'[경고] {name} {prefix} 조회 실패: {exc}', file=sys.stderr)
            count, trend, capped = None, None, False
        signal[f'{prefix}_count'] = count
        signal[f'{prefix}_trend'] = trend
        signal[f'{prefix}_capped'] = capped
    return signal, articles


def build(end: str | None = None, daily_bars: dict[str, list[dict]] | None = None) -> dict:
    """daily_bars를 넘기면 조회한 종목별 일봉을 담아 성과 계산에서 다시 조회하지 않게 한다."""
    daily_bars = {} if daily_bars is None else daily_bars
    now = datetime.now(KST)
    end = end or now.date().isoformat()
    cutoff = closed_bar_cutoff(date.fromisoformat(end), now)
    volumes = {}
    breakouts = {}
    get_weekly = guarded('주봉', lambda code: fetch_weekly_bars(code, cutoff))

    markets = {}
    for market, code in MARKET_CODES.items():
        markets[market] = {}
        for group, (investor, side) in FLOW_RANK_GROUPS.items():
            rows = fetch_flow_ranking(investor, side, market_code=code).to_dict('records')
            markets[market][group] = rows
            print(f'{market} {group}: {len(rows)}종목', flush=True)
    flow_time = datetime.now(KST)
    flow_trade_date = _flow_trade_date(flow_time)
    # 연기금 금액은 날짜를 지정하는 상세 조회에만 있다.
    detail_day = flow_trade_date and flow_trade_date.replace('-', '')
    get_days = guarded('일별 수급', lambda code: fetch_investor_days(code, detail_day, max_attempts=3))
    codes = dict.fromkeys(row['code'] for groups in markets.values() for rows in groups.values() for row in rows)
    days = {code: get_days(code) for code in codes}
    markets, flow_excluded = apply_daily_flow(markets, days, flow_trade_date)
    top30_compared_date = mark_new_entries(markets, load_history(), flow_trade_date)
    news_cache: dict[str, dict] = {}
    articles: dict[str, list[dict] | None] = {}
    for groups in markets.values():
        for group, candidates in groups.items():
            for row in candidates:
                if row['code'] in news_cache:
                    continue
                news_cache[row['code']], articles[row['code']] = _collect_news_signal(row['name'], end)
                try:
                    bars = daily_bars[row['code']] = fetch_daily_volumes(row['code'], cutoff)
                    volumes[row['code']] = volume_signal(bars, cutoff)
                except Exception as exc:
                    print(f"[경고] {row['code']} 거래량 조회 실패: {exc}", file=sys.stderr)
                    continue
                try:
                    breakouts[row['code']] = price_signals(bars, get_weekly(row['code']), cutoff)
                except Exception as exc:
                    print(f"[경고] {row['code']} 가격 신호 계산 실패: {exc!r}", file=sys.stderr)
            groups[group] = attach_news_signal(candidates, news_cache)

    end_day = date.fromisoformat(end)
    try:
        highlights = build_highlights(
            markets, volumes, articles, end_day, days,
            lambda code: fetch_opinions(code, end_day, max_attempts=2),
        )
    except Exception as exc:
        print(f'[경고] 체크할 종목 선정 실패: {exc!r}', file=sys.stderr)
        highlights = None

    return {'generated_at': end, 'flow_fetched_at': flow_time.strftime('%Y-%m-%d %H:%M'),
            'flow_trade_date': flow_trade_date, 'flow_excluded': flow_excluded,
            'top30_compared_date': top30_compared_date, 'highlights': highlights,
            'markets': markets, 'volumes': volumes, 'breakouts': breakouts}


def main() -> None:
    daily_bars: dict[str, list[dict]] = {}
    data = build(daily_bars=daily_bars)
    try:
        data['signal_stats'] = track_signals(data, daily_bars)
    except Exception as exc:
        print(f'[경고] 신호 이력 처리 실패: {exc!r}', file=sys.stderr)
        data['signal_stats'] = None
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / 'data.json').write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8',
    )
    record_lists(data['markets'], data['flow_trade_date'])
    print(f'docs/data.json 갱신 완료 ({data["generated_at"]})')


if __name__ == '__main__':
    main()

