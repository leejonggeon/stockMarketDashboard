from unittest.mock import Mock

import pytest

from src.collectors import investor_flow as flow


@pytest.mark.parametrize(('investor', 'side', 'expected'), [('1', '0', 349.36), ('2', '1', -57.89)])
def test_amount_ranking(monkeypatch, investor, side, expected):
    monkeypatch.setattr(flow, '_get_token', lambda: 'test')
    monkeypatch.setenv('KIS_APP_KEY', 'test')
    monkeypatch.setenv('KIS_APP_SECRET', 'test')
    row = {'mksc_shrn_iscd': '123456', 'hts_kor_isnm': '종목',
           'frgn_ntby_tr_pbmn': '34936', 'orgn_ntby_tr_pbmn': '-5789', 'fund_ntby_tr_pbmn': '1250'}
    response = Mock()
    response.json.return_value = {'rt_cd': '0', 'output': [row]}
    request = Mock(return_value=response)
    monkeypatch.setattr(flow, '_request_with_retry', request)
    result = flow.fetch_flow_ranking(investor, side)
    assert request.call_args.args[2]['FID_DIV_CLS_CODE'] == '1'
    assert result.iloc[0]['net_amount_eok'] == expected
    assert result.iloc[0]['pension_eok'] == 12.5