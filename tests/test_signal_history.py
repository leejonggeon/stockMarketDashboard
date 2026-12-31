import json
from datetime import date

import pandas as pd
import pytest

from src import build_dashboard, signal_history
from src.signal_history import collect_signals, fill_returns, load_history, save_history, summarize, track_signals

DAYS = [d.date().isoformat() for d in pd.bdate_range('2026-11-02', periods=30)]


def stock_bars(prices):
    return [{'stck_bsop_date': d.replace('-', ''), 'stck_oprc': str(o), 'stck_clpr': str(c)} for d, (o, c) in prices.items()]


def index_bars(prices):
    return [{'stck_bsop_date': d.replace('-', ''), 'bstp_nmix_oprc': str(o), 'bstp_nmix_prpr': str(c)} for d, (o, c) in prices.items()]


FLAT_INDEX = {'KOSPI': index_bars({d: (100, 100) for d in DAYS})}


def record(kinds, returns=None):
    return {'signals': {'KOSPI': kinds}, 'returns': returns or {}}


def make_data(day=DAYS[0], **changes):
    def row(code, foreign, institution, confirmed=True):
        return {'code': code, 'foreign_eok': foreign, 'institution_eok': institution, 'flow_confirmed': confirmed}
    return {
        'flow_trade_date': day,
        'markets': {'KOSPI': {'foreign_net_buy': [row('A', 1, 2), row('B', 1, -2), row('C', 1, 2, False)],
                              'foreign_net_sell': [row('D', -1, -2)]}},
        'volumes': {'A': {'days': [day], 'daily': 2.0}, 'B': {'days': [day], 'daily': None},
                    'D': {'days': ['2026-10-30'], 'daily': 9.0}},
        'breakouts': {'A': {'date': day, 'signals': [{'kind': 'pivot', 'side': 'up'}, {'kind': 'week52', 'side': 'up', 'kept': True}]},
                      'B': None,
                      'D': {'date': '2026-10-30', 'signals': [{'kind': 'day60', 'side': 'down'}]}},
        'highlights': {'KOSPI': {'cards': [{'code': 'A'}], 'sell_cards': [{'code': 'D'}]}}, **changes}


def test_collects_only_confirmed_new_signals_of_the_day():
    assert collect_signals(make_data(), DAYS[0]) == {'KOSPI': {
        'card_buy': ['A'], 'joint_buy': ['A'], 'pivot_up': ['A'], 'surge': ['A'], 'card_sell': ['D'], 'joint_sell': ['D']}}


def test_returns_run_from_next_open_to_horizon_close():
    prices = {d: (100, 100) for d in DAYS}
    prices[DAYS[0]], prices[DAYS[1]], prices[DAYS[5]], prices[DAYS[20]] = (1, 1), (200, 999), (999, 220), (999, 150)
    index = {**{d: (100, 100) for d in DAYS}, DAYS[5]: (100, 104)}
    history = {DAYS[0]: record({'surge': ['A']})}
    fill_returns(history, {'KOSPI': index_bars(index)}, {'A': stock_bars(prices)}.get)
    assert history[DAYS[0]]['returns'] == {
        '5': {'end': DAYS[5], 'index': {'KOSPI': 4.0}, 'stocks': {'A': 10.0}},
        '20': {'end': DAYS[20], 'index': {'KOSPI': 0.0}, 'stocks': {'A': -25.0}}}


def test_waits_until_horizon_passes():
    history = {DAYS[24]: record({'surge': ['A']}), DAYS[25]: record({'surge': ['A']})}
    fill_returns(history, FLAT_INDEX, {'A': stock_bars({d: (100, 100) for d in DAYS})}.get)
    assert list(history[DAYS[24]]['returns']) == ['5'] and history[DAYS[25]]['returns'] == {}


def test_failed_fetch_is_retried_but_halted_stock_is_excluded():
    history = {DAYS[0]: record({'surge': ['A', 'B']})}
    halted = {**{d: (100, 100) for d in DAYS}, DAYS[1]: (0, 100)}
    fill_returns(history, FLAT_INDEX, {'B': stock_bars(halted)}.get)
    assert history[DAYS[0]]['returns']['5']['stocks'] == {'B': None}
    fill_returns(history, FLAT_INDEX, {'A': stock_bars({d: (100, 100) for d in DAYS})}.get)
    assert history[DAYS[0]]['returns']['5']['stocks'] == {'A': 0.0, 'B': None}
    surge = next(r for r in summarize(history)['rows'] if r['kind'] == 'surge')
    assert surge['d5'] == {'count': 1, 'excluded': 1, 'return': 0.0, 'excess': 0.0, 'beat_pct': 0}


def test_summary_counts_overlapping_signals_once():
    def result(start, value):
        return {'5': {'end': DAYS[start + 5], 'index': {'KOSPI': 1.0}, 'stocks': {'A': value}}}
    history = {DAYS[i]: record({'surge': ['A']}, result(i, value)) for i, value in ((0, 5.0), (1, 99.0), (4, 99.0), (5, -1.0))}
    surge = next(r for r in summarize(history)['rows'] if r['kind'] == 'surge')
    assert surge['recorded'] == 4 and surge['d20'] is None
    assert surge['d5'] == {'count': 2, 'excluded': 0, 'return': 2.0, 'excess': 1.0, 'beat_pct': 50}


@pytest.mark.parametrize('changes', [
    {'flow_trade_date': DAYS[1]}, {'highlights': None}, {'markets': {'KOSPI': {'foreign_net_buy': []}}}])
def test_mismatched_or_incomplete_run_keeps_existing_record(tmp_path, monkeypatch, changes):
    monkeypatch.setattr(signal_history, 'fetch_index_bars', lambda code, cutoff: [])
    path = tmp_path / 'data' / 'signals.jsonl'
    saved = {DAYS[0]: record({'surge': ['Z']})}
    save_history(saved, path)
    track_signals(make_data(**changes), {}, path)
    assert load_history(path) == saved


def test_records_signals_and_survives_index_failure(tmp_path, monkeypatch):
    def fail(code, cutoff):
        raise RuntimeError('장애')
    monkeypatch.setattr(signal_history, 'fetch_index_bars', fail)
    path = tmp_path / 'signals.jsonl'
    stats = track_signals(make_data(), {}, path)
    assert stats['since'] == DAYS[0] and stats['days'] == 1
    assert list(load_history(path)) == [DAYS[0]]


def test_matured_signals_reuse_bars_from_the_build(tmp_path, monkeypatch):
    index = index_bars({d: (100, 100) for d in DAYS[:6]})
    monkeypatch.setattr(signal_history, 'fetch_index_bars', lambda code, cutoff: index)
    fetched = []

    def fetch(code, cutoff):
        fetched.append((code, cutoff))
        return stock_bars({d: (100, 110) for d in DAYS[:6]})
    monkeypatch.setattr(signal_history, 'fetch_daily_volumes', fetch)
    path = tmp_path / 'signals.jsonl'
    save_history({DAYS[0]: record({'surge': ['A', 'Z']})}, path)
    track_signals(make_data(DAYS[5]), {'A': stock_bars({d: (100, 120) for d in DAYS[:6]})}, path)
    assert fetched == [('Z', date.fromisoformat(DAYS[5]))]
    assert load_history(path)[DAYS[0]]['returns']['5']['stocks'] == {'A': 20.0, 'Z': 10.0}


def test_main_writes_dashboard_even_if_tracking_fails(tmp_path, monkeypatch):
    data = {'generated_at': '2026-12-31', 'markets': {}, 'flow_trade_date': None}
    monkeypatch.setattr(build_dashboard, 'DOCS_DIR', tmp_path)
    monkeypatch.setattr(build_dashboard, 'build', lambda daily_bars: dict(data))
    monkeypatch.setattr(build_dashboard, 'record_lists', lambda *args: None)

    def fail(*args):
        raise ValueError('손상된 이력')
    monkeypatch.setattr(build_dashboard, 'track_signals', fail)
    build_dashboard.main()
    assert json.loads((tmp_path / 'data.json').read_text(encoding='utf-8')) == {**data, 'signal_stats': None}
