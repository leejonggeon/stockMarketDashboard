"""네이버 검색과 구글 뉴스 RSS의 기사 발행일을 출처별로 집계합니다."""
import html
import os
import re
from collections import Counter
from datetime import timedelta
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import pandas as pd
import requests

from src.config import (
    NEWS_DISPLAY_COUNT, NEWS_GOOGLE_MAX_RESULTS, NEWS_LOOKBACK_CALENDAR_DAYS,
    NEWS_NAVER_MAX_RESULTS, NEWS_TREND_DAYS,
)


def _kst_timestamp(value: str) -> pd.Timestamp:
    return pd.Timestamp(parsedate_to_datetime(value)).tz_convert('Asia/Seoul').tz_localize(None)


def trend_window_start(end: str) -> pd.Timestamp:
    return pd.Timestamp(end).normalize() - timedelta(days=NEWS_TREND_DAYS - 1)


def _clean_title(value: str) -> str:
    return html.unescape(re.sub(r'</?b>', '', value)).strip()


def fetch_news_articles(
    query: str, display: int = NEWS_DISPLAY_COUNT, since: pd.Timestamp | None = None,
) -> list[dict]:
    """최신순으로 기사를 받아 발행 시각·제목·링크 목록을 반환한다.

    네이버 검색 API는 날짜 범위 필터가 없고 한 번에 최대 100건만 주므로, `since`보다 오래된
    기사가 나오거나 API 상한(`NEWS_NAVER_MAX_RESULTS`)에 닿을 때까지 페이지를 넘겨 받는다.
    """
    headers = {
        'X-Naver-Client-Id': os.environ['NAVER_CLIENT_ID'].strip(),
        'X-Naver-Client-Secret': os.environ['NAVER_CLIENT_SECRET'].strip(),
    }
    articles: list[dict] = []
    for start in range(1, NEWS_NAVER_MAX_RESULTS + 1, display):
        resp = requests.get(
            'https://openapi.naver.com/v1/search/news.json',
            headers=headers,
            params={'query': query, 'display': display, 'start': start, 'sort': 'date'},
            timeout=10,
        )
        resp.raise_for_status()
        items = resp.json()['items']
        page = []
        for item in items:
            try:
                stamp = _kst_timestamp(item['pubDate'])
            except (ValueError, TypeError):
                continue
            page.append({'stamp': stamp, 'title': _clean_title(item.get('title', '')),
                         'link': item.get('originallink') or item.get('link', '')})
        articles.extend(page)
        if len(items) < display or (since is not None and page and min(a['stamp'] for a in page) < since):
            break
    return articles


def fetch_news_dates(
    query: str, display: int = NEWS_DISPLAY_COUNT, since: pd.Timestamp | None = None,
) -> list[pd.Timestamp]:
    return [article['stamp'] for article in fetch_news_articles(query, display, since)]


def is_capped(dates: list[pd.Timestamp], end: str, limit: int) -> bool:
    """API 상한만큼 받았는데도 가장 오래된 기사가 7일 구간 안이면 실제 건수가 더 많을 수 있다."""
    return len(dates) >= limit and min(dates) >= trend_window_start(end)


def fetch_google_dates(query: str) -> list[pd.Timestamp]:
    resp = requests.get('https://news.google.com/rss/search', params={
        'q': f'"{query}" when:{NEWS_LOOKBACK_CALENDAR_DAYS}d',
        'hl': 'ko', 'gl': 'KR', 'ceid': 'KR:ko',
    }, timeout=10)
    resp.raise_for_status()
    channel = ElementTree.fromstring(resp.content).find('channel')
    if channel is None:
        raise ValueError('구글 뉴스 RSS 채널 없음')
    return [_kst_timestamp(item.findtext('pubDate', '')) for item in channel.findall('item')]


def summarize_dates(dates: list[pd.Timestamp], end: str) -> tuple[int, list[int]]:
    last = pd.Timestamp(end).normalize()
    counts = Counter((last - stamp.normalize()).days for stamp in dates)
    trend = [counts[i] for i in reversed(range(NEWS_TREND_DAYS))]
    return sum(trend), trend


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


def count_recent_news_total(query: str, end: str, calendar_days: int = NEWS_LOOKBACK_CALENDAR_DAYS) -> int:
    """최근 `calendar_days`일간 누적 뉴스 건수(단일 수치)를 반환한다."""
    dates = fetch_news_dates(query)
    end_ts = pd.Timestamp(end)
    cutoff = end_ts - pd.Timedelta(days=calendar_days)
    return sum(1 for d in dates if cutoff <= d <= end_ts)


def count_daily_news(query: str, end: str, days: int) -> list[int]:
    """최근 `days`일간 일자별 뉴스 건수를 과거→최신 순 리스트로 반환한다(추이선용)."""
    dates = [d.normalize() for d in fetch_news_dates(query)]
    end_day = pd.Timestamp(end).normalize()
    return [
        sum(1 for d in dates if d == end_day - pd.Timedelta(days=i))
        for i in range(days - 1, -1, -1)
    ]
