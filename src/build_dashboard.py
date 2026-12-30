"""관심 종목 대시보드 데이터를 생성하는 메인 엔트리포인트.

실행 순서:
  1. 시가총액 상위 종목 유니버스 산출
  2. 종목별 외국인+기관 순매수(KIS) + 최근 뉴스 언급량(네이버) 수집
  3. 1일/1주/1개월 기준 관심도 점수 산출
  4. docs/data.json 에 기록 (GitHub Pages가 그대로 서빙)

사용 예:
    python -m src.build_dashboard
"""
import json
import sys
from datetime import date
from pathlib import Path

from src.collectors.investor_flow import FLOW_COLUMNS, load_investor_flow
from src.collectors.news import count_recent_news
from src.config import FLOW_LOOKBACK_CALENDAR_DAYS, PERIODS, TOP_N, UNIVERSE_SIZE
from src.scoring import compute_attention_scores
from src.universe import get_universe

DOCS_DIR = Path(__file__).resolve().parent.parent / 'docs'


def _collect_row(code: str, name: str, end: str) -> dict | None:
    flow = load_investor_flow(code, end, FLOW_LOOKBACK_CALENDAR_DAYS)
    if flow.empty:
        return None
    net_buy_total = flow[FLOW_COLUMNS].sum(axis=1)  # 외국인+기관 합산 순매수 수량

    row = {'code': code, 'name': name}
    for label, trading_days in PERIODS.items():
        row[f'net_buy_{label}'] = float(net_buy_total.tail(trading_days).sum())

    news_counts = count_recent_news(name, end, PERIODS)
    for label, count in news_counts.items():
        row[f'news_count_{label}'] = count

    return row


def build(end: str | None = None) -> dict:
    end = end or date.today().strftime('%Y-%m-%d')
    universe = get_universe(UNIVERSE_SIZE)
    print(f'유니버스 {len(universe)}종목 (기준일 {end})')

    rows = []
    for i, r in enumerate(universe.itertuples(), start=1):
        print(f'  [{i}/{len(universe)}] {r.Code} {r.Name}', end='\r', file=sys.stderr)
        try:
            row = _collect_row(r.Code, r.Name, end)
        except Exception as exc:
            print(f'\n  [경고] {r.Code} {r.Name} 수집 실패: {exc}', file=sys.stderr)
            continue
        if row is not None:
            rows.append(row)
    print(f'\n수집 완료: {len(rows)}/{len(universe)}종목')

    periods_result = compute_attention_scores(rows, PERIODS)
    for label in periods_result:
        periods_result[label] = periods_result[label][:TOP_N]

    return {'generated_at': end, 'periods': periods_result}


def main() -> None:
    data = build()
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / 'data.json').write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8',
    )
    print(f'docs/data.json 갱신 완료 ({data["generated_at"]})')


if __name__ == '__main__':
    main()
