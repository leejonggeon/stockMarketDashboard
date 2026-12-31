from datetime import date, datetime

import pandas as pd

from src.volume import KST, closed_bar_cutoff, volume_signal


def bars(values):
    return [{'stck_bsop_date': d.strftime('%Y%m%d'), 'acml_vol': str(v)}
            for d, v in zip(pd.bdate_range('2026-01-05', periods=len(values)), values)]


def test_distinct_windows_and_dates():
    rows = bars([100] * 20 + [200] * 4 + [400, 9999])
    end = date.fromisoformat(rows[-2]['stck_bsop_date'])
    signal = volume_signal(list(reversed(rows + rows[:1])), end)
    assert signal['daily'] == 400 / 180
    assert signal['weekly'] == 2.4
    assert len(signal['days']) == 25 and signal['days'][-1] == end.isoformat()


def test_insufficient_zero_and_missing():
    end = date(2026, 3, 1)
    for values in ([10] * 5, [0] * 25, [1] * 24 + ['']):
        signal = volume_signal(bars(values), end)
        assert signal['daily'] is None and signal['weekly'] is None
    assert volume_signal(bars([10] * 5 + [0]), end)['daily'] == 0


def test_before_and_after_final_bar_cutoff():
    day = date(2026, 12, 30)
    for hour in (7, 14, 18):
        assert closed_bar_cutoff(day, datetime(2026, 12, 30, hour, tzinfo=KST)) == date(2026, 12, 29)
    assert closed_bar_cutoff(day, datetime(2026, 12, 30, 18, 30, tzinfo=KST)) == day