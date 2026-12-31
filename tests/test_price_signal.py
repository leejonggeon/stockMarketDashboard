from datetime import date
from unittest.mock import patch

import pandas as pd
import pytest

from src.collectors import investor_flow
from src.price_signal import price_signals

END = date(2026, 12, 30)


def bars(closes, freq='B', end=END, mirror=False):
    days = pd.date_range(end=end, periods=len(closes), freq=freq)
    prices = [1000 - c if mirror else c for c in closes]
    return [{'stck_bsop_date': d.strftime('%Y%m%d'), 'stck_hgpr': str(p + 1), 'stck_lwpr': str(p - 1),
             'stck_clpr': str(p)} for d, p in zip(days, prices)]


def kinds(result):
    return [(s['kind'], s['side']) for s in result['signals']]


REBOUND = [200] + [100] * 6 + [150] + [120] * 6


@pytest.mark.parametrize(('mirror', 'side', 'price'), [(False, 'up', 151), (True, 'down', 849)])
def test_pivot_break_below_older_peak(mirror, side, price):
    rows = bars(REBOUND + [160], mirror=mirror)
    [signal] = price_signals(list(reversed(rows)), None, END)['signals']
    day = rows[7]['stck_bsop_date']
    assert signal == {'kind': 'pivot', 'side': side, 'date': f'{day[:4]}-{day[4:6]}-{day[6:]}', 'price': price}


def test_pivot_needs_close_above_and_fires_once():
    assert kinds(price_signals(bars(REBOUND + [151]), None, END)) == []
    assert kinds(price_signals(bars(REBOUND + [160, 170]), None, END)) == []


def test_pivot_needs_five_later_bars():
    assert kinds(price_signals(bars([100] * 6 + [150] + [120] * 4 + [160]), None, END)) == []
    assert kinds(price_signals(bars([100] * 6 + [150] + [120] * 5 + [160]), None, END)) == [('pivot', 'up')]


@pytest.mark.parametrize(('mirror', 'side'), [(False, 'up'), (True, 'down')])
def test_day60_only_on_first_day_with_enough_history(mirror, side):
    assert kinds(price_signals(bars([100] * 61 + [110], mirror=mirror), None, END)) == [('day60', side)]
    assert kinds(price_signals(bars([100] * 60 + [110], mirror=mirror), None, END)) == []
    assert kinds(price_signals(bars([100] * 61 + [110, 120], mirror=mirror), None, END)) == []


def test_week52_uses_daily_close_and_marks_kept():
    daily = bars([100, 100])
    monday = date(2026, 12, 21)

    def week(closes):
        current = bars([900], end=date(2026, 12, 28))
        return price_signals(daily, bars(closes, 'W-MON', monday) + current, END)['signals']

    assert week([90] * 52) == [{'kind': 'week52', 'side': 'up', 'kept': False}]
    assert week([80] * 52 + [90]) == [{'kind': 'week52', 'side': 'up', 'kept': True}]
    assert week([110] * 53) == [{'kind': 'week52', 'side': 'down', 'kept': False}]
    assert week([90] * 51) == []


def test_ignores_later_and_halted_bars():
    rows = bars(REBOUND + [160])
    halted = {'stck_bsop_date': '20261230', 'stck_hgpr': '0', 'stck_lwpr': '0', 'stck_clpr': '160'}
    result = price_signals(rows[:-1] + [halted], None, END)
    assert result == {'date': '2026-12-29', 'signals': []}
    assert price_signals(rows, None, date(2026, 12, 29)) == result
    assert price_signals(rows[:1], None, END) is None


@pytest.mark.parametrize(('fetch', 'period'), [('fetch_daily_volumes', 'D'), ('fetch_weekly_bars', 'W')])
def test_chart_requests_use_adjusted_prices(monkeypatch, fetch, period):
    monkeypatch.setenv('KIS_APP_KEY', 'k')
    monkeypatch.setenv('KIS_APP_SECRET', 's')
    with patch.object(investor_flow, '_get_token', return_value='t'), \
         patch.object(investor_flow, '_request_with_retry') as request:
        request.return_value.json.return_value = {'rt_cd': '0', 'output2': []}
        assert getattr(investor_flow, fetch)('005930', END) == []
    params = request.call_args.args[2]
    assert (params['FID_PERIOD_DIV_CODE'], params['FID_ORG_ADJ_PRC']) == (period, '0')
