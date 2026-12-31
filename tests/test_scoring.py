from src.scoring import attach_news_signal


def test_attach_news_signal_merges_by_code():
    candidates = [
        {'code': 'A', 'name': '종목A', 'net_qty': 1000},
        {'code': 'B', 'name': '종목B', 'net_qty': 500},
    ]
    news_by_code = {'A': {'news_count': 10, 'news_trend': [0, 1, 2]}}

    result = attach_news_signal(candidates, news_by_code)

    assert result[0]['news_count'] == 10
    assert result[0]['news_trend'] == [0, 1, 2]
    assert result[0]['net_qty'] == 1000


def test_attach_news_signal_defaults_when_missing():
    candidates = [{'code': 'A', 'name': '종목A', 'net_qty': 1000}]

    result = attach_news_signal(candidates, {})

    assert result[0]['news_count'] == 0
    assert result[0]['news_trend'] == []

