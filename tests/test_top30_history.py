from src.top30_history import load_history, mark_new_entries, record_lists


def _markets(buy, sell=('S',)):
    return {'KOSPI': {'foreign_net_buy': [{'code': c} for c in buy], 'foreign_net_sell': [{'code': c} for c in sell]}}


def test_same_trade_date_is_replaced_and_days_stay_sorted(tmp_path):
    path = tmp_path / 'data' / 'history.jsonl'
    record_lists(_markets('AB'), '2027-01-04', path)
    record_lists(_markets('AC'), '2026-12-30', path)
    record_lists(_markets('BD'), '2027-01-04', path)
    history = load_history(path)
    assert list(history) == ['2026-12-30', '2027-01-04']
    assert history['2027-01-04']['KOSPI']['foreign_net_buy'] == ['B', 'D']
    assert path.read_bytes().count(b'\n') == 2


def test_unknown_date_or_empty_list_is_not_recorded(tmp_path):
    path = tmp_path / 'history.jsonl'
    record_lists(_markets('A'), None, path)
    record_lists(_markets('A', sell=()), '2026-12-30', path)
    assert not path.exists() and load_history(path) == {}


def test_new_entries_compare_with_previous_trade_date_in_same_list(tmp_path):
    path = tmp_path / 'history.jsonl'
    record_lists(_markets('XY'), '2026-12-29', path)
    record_lists(_markets('AS'), '2026-12-30', path)
    record_lists(_markets('Z'), '2027-01-04', path)
    markets = _markets('AX', sell='SA')
    assert mark_new_entries(markets, load_history(path), '2027-01-04') == '2026-12-30'
    assert [r['is_new'] for r in markets['KOSPI']['foreign_net_buy']] == [False, True]
    assert [r['is_new'] for r in markets['KOSPI']['foreign_net_sell']] == [False, True]


def test_without_earlier_record_nothing_is_marked():
    markets = _markets('A')
    history = {'2026-12-30': {'KOSPI': {'foreign_net_buy': [], 'foreign_net_sell': []}}}
    assert mark_new_entries(markets, history, '2026-12-30') is None
    assert mark_new_entries(markets, history, None) is None
    assert 'is_new' not in markets['KOSPI']['foreign_net_buy'][0]
