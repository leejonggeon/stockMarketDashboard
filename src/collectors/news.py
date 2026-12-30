"""네이버 뉴스 검색 API로 종목별 최근 뉴스 언급량을 가져옵니다."""
import os
from email.utils import parsedate_to_datetime

import pandas as pd
import requests

from src.config import NEWS_DISPLAY_COUNT, NEWS_LOOKBACK_CALENDAR_DAYS


def fetch_news_dates(query: str, display: int = NEWS_DISPLAY_COUNT) -> list[pd.Timestamp]:
    """최신순으로 기사를 받아 발행 시각 목록만 반환한다 (언급량 집계용).

    네이버 검색 API는 날짜 범위 필터를 지원하지 않으므로, 최신순 상위 `display`건을 받아
    클라이언트에서 lookback 기간으로 자른다 — 언급량이 매우 많은 종목은 `display`건이
    lookback 기간을 다 못 채울 수 있어 실제보다 적게 집계될 수 있다(과소추정 방향이라
    점수 역전 위험은 낮음).
    """
    resp = requests.get(
        'https://openapi.naver.com/v1/search/news.json',
        headers={
            'X-Naver-Client-Id': os.environ['NAVER_CLIENT_ID'].strip(),
            'X-Naver-Client-Secret': os.environ['NAVER_CLIENT_SECRET'].strip(),
        },
        params={'query': query, 'display': display, 'sort': 'date'},
        timeout=10,
    )
    resp.raise_for_status()
    items = resp.json().get('items', [])
    dates = []
    for item in items:
        try:
            dates.append(pd.Timestamp(parsedate_to_datetime(item['pubDate'])).tz_localize(None))
        except (ValueError, TypeError):
            continue
    return dates


def count_recent_news(query: str, end: str, windows_days: dict[str, int]) -> dict[str, int]:
    """`windows_days`(예: {'1d': 1, '1w': 5, '1m': 20})별 최근 뉴스 건수를 반환한다.

    집계 기준은 달력일(`NEWS_LOOKBACK_CALENDAR_DAYS`까지만 조회)이고, windows_days는
    거래일 수지만 근사치로 달력일처럼 취급한다(뉴스 언급량은 거래일 구분이 의미 없음).
    """
    dates = fetch_news_dates(query)
    end_ts = pd.Timestamp(end)
    counts = {}
    for label, trading_days in windows_days.items():
        calendar_days = min(trading_days * 1.6, NEWS_LOOKBACK_CALENDAR_DAYS)  # 거래일->달력일 근사 환산
        cutoff = end_ts - pd.Timedelta(days=calendar_days)
        counts[label] = sum(1 for d in dates if cutoff <= d <= end_ts)
    return counts
