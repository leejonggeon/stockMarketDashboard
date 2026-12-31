from unittest.mock import Mock, patch

import pandas as pd

from src.build_dashboard import _collect_news_signal
from src.collectors.news import fetch_google_dates, fetch_news_dates, is_capped, summarize_dates


def test_google_rss_buckets_use_seoul_date():
    xml = b'<rss><channel><item><pubDate>Tue, 29 Dec 2026 16:00:00 GMT</pubDate></item></channel></rss>'
    with patch('src.collectors.news.requests.get', return_value=Mock(content=xml)):
        count, trend = summarize_dates(fetch_google_dates('삼성전자'), '2026-12-31')
    assert count == 1
    assert trend == [0, 0, 0, 0, 0, 1, 0]


def test_total_matches_seven_daily_buckets_only():
    dates = pd.to_datetime(['2026-12-24', '2026-12-25', '2026-12-31', '2026-12-31', '2027-01-01'])
    assert summarize_dates(list(dates), '2026-12-31') == (3, [1, 0, 0, 0, 0, 0, 2])


def test_google_failure_is_not_zero_or_naver_failure():
    with patch('src.build_dashboard.fetch_news_articles', return_value=[]), \
         patch('src.build_dashboard.fetch_google_dates', side_effect=ValueError('invalid RSS')):
        signal, articles = _collect_news_signal('종목', '2026-12-31')
    assert articles == []
    assert signal == {'news_count': 0, 'news_trend': [0] * 7, 'news_capped': False,
                      'google_news_count': None, 'google_news_trend': None, 'google_news_capped': False}


def _naver_page(stamps):
    items = [{'pubDate': s} for s in stamps]
    return Mock(json=Mock(return_value={'items': items}), raise_for_status=Mock())


def test_naver_pages_until_older_than_window(monkeypatch):
    monkeypatch.setenv('NAVER_CLIENT_ID', 'id')
    monkeypatch.setenv('NAVER_CLIENT_SECRET', 'secret')
    recent = 'Thu, 31 Dec 2026 01:00:00 +0900'
    old = 'Mon, 21 Dec 2026 01:00:00 +0900'
    pages = [_naver_page([recent, recent]), _naver_page([recent, old]), _naver_page([old, old])]
    with patch('src.collectors.news.requests.get', side_effect=pages) as get:
        dates = fetch_news_dates('종목', display=2, since=pd.Timestamp('2026-12-25'))
    assert len(dates) == 4
    assert [c.kwargs['params']['start'] for c in get.call_args_list] == [1, 3]


def test_is_capped_only_when_limit_reached_inside_window():
    inside = [pd.Timestamp('2026-12-30')] * 3
    assert is_capped(inside, '2026-12-31', 3)
    assert not is_capped(inside, '2026-12-31', 4)
    assert not is_capped(inside + [pd.Timestamp('2026-12-01')], '2026-12-31', 4)
    assert not is_capped([], '2026-12-31', 3)