from datetime import datetime
from unittest.mock import patch

import pandas as pd
import pytest

from src import build_dashboard
from src.volume import KST


def test_build_records_flow_fetch_time_and_markets():
    frame = pd.DataFrame([{'code': '005930', 'name': '삼성전자', 'net_amount_eok': 1.0,
                           'foreign_eok': 1.0, 'institution_eok': 1.0}])
    with patch('src.build_dashboard.fetch_flow_ranking', return_value=frame), \
         patch('src.build_dashboard._collect_news_signal', return_value=({'news_count': 0, 'news_trend': [0] * 7}, [])), \
         patch('src.build_dashboard.build_highlights', side_effect=RuntimeError('장애')), \
         patch('src.build_dashboard.fetch_investor_days', return_value=[]), \
         patch('src.build_dashboard.fetch_daily_volumes', return_value=[]), \
         patch('src.build_dashboard.fetch_weekly_bars', side_effect=RuntimeError('장애')), \
         patch('src.build_dashboard.price_signals', return_value={'signals': []}) as signals, \
         patch('src.build_dashboard.volume_signal', return_value={'days': []}):
        data = build_dashboard.build('2026-12-31')
    assert signals.call_args.args[1] is None
    assert data['breakouts'] == {'005930': {'signals': []}}
    assert pd.Timestamp(data['flow_fetched_at']).year >= 2026
    assert len(data['flow_fetched_at']) == len('2026-12-31 14:05')
    assert set(data['markets']) == {'KOSPI', 'KOSDAQ'}
    assert data['highlights'] is None
    assert not data['markets']['KOSPI']['foreign_net_buy'][0]['flow_confirmed']


@pytest.mark.parametrize(('hour', 'expected'), [(9, None), (15, '2026-12-30')])
def test_flow_trade_date_ignores_day_before_first_tally(hour, expected):
    bars = [{'stck_bsop_date': '20261230', 'acml_vol': '100'}, {'stck_bsop_date': '20261229', 'acml_vol': '90'}]
    with patch('src.build_dashboard.fetch_daily_volumes', return_value=bars):
        assert build_dashboard._flow_trade_date(datetime(2026, 12, 30, hour, tzinfo=KST)) == expected
        assert build_dashboard._flow_trade_date(datetime(2026, 12, 31, hour, tzinfo=KST)) == '2026-12-30'
