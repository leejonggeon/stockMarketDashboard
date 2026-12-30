import pandas as pd

from src.scoring import compute_attention_scores


def test_compute_attention_scores_ranks_higher_values_first():
    rows = [
        {'code': 'A', 'name': '종목A', 'news_count_1d': 10, 'net_buy_1d': 1000},
        {'code': 'B', 'name': '종목B', 'news_count_1d': 1, 'net_buy_1d': -500},
        {'code': 'C', 'name': '종목C', 'news_count_1d': 5, 'net_buy_1d': 200},
    ]
    result = compute_attention_scores(rows, {'1d': 1})

    scores = result['1d']
    assert [r['code'] for r in scores] == ['A', 'C', 'B']
    assert scores[0]['score'] > scores[-1]['score']


def test_compute_attention_scores_handles_single_stock():
    rows = [{'code': 'A', 'name': '종목A', 'news_count_1d': 3, 'net_buy_1d': 100}]
    result = compute_attention_scores(rows, {'1d': 1})
    assert result['1d'][0]['score'] == 0.5
