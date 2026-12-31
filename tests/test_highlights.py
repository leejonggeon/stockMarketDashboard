from datetime import date

import pandas as pd
import pytest

from src.daily_flow import apply_daily_flow, joint_streak, summarize_day
from src.highlights import build_highlights, classify_title, guarded, summarize_news, summarize_reports

END = date(2026, 12, 31)


@pytest.mark.parametrize(('name', 'title', 'expected'), [
    ('삼성바이오로직스', '삼성바이오로직스, 1803억 규모 수주', 'positive'),
    ('셀트리온', '셀트리온, 일본서 품목허가 획득', 'positive'),
    ('카카오', '카카오 "결제·계약 땐 사람 승인 받는다"', None),
    ('카카오', '카카오게임즈, 사상 최대 실적', None),
    ('에코프로', '에코프로비엠, 공급계약 체결', None),
    ('LIG디펜스앤에어로스페이스', '센서뷰, LIG디펜스앤에어로스페이스와 10억원 규모 공급계약', None),
    ('HMM', 'HMM 수주잔고 감소', None),
    ('SK이노베이션', '에코프로비엠, SK이노베이션 양극재 공급계약 10조원→1조5850억원 정정', 'caution'),
    ('에코프로비엠', '에코프로비엠, SK이노베이션 양극재 공급계약 10조원→1조5850억원 정정', 'caution'),
    ('에코프로비엠', '에코프로비엠, SK이노 양극재 공급계약 10.1조→1.5조', 'caution'),
    ('삼성바이오로직스', '[데스크칼럼] 삼성바이오로직스, 비 온 뒤 더 단단해지길', None),
    ('삼성바이오로직스', "삼성바이오로직스, 파업 리스크 해소…'수주 족쇄' 풀었다", None),
    ('LG화학', 'KB증권 "LG화학, 업황 회복 기대…지주사 할인 축소"', None),
    ('에코프로', '에코프로, 내년 흑자경영 주력...전고체·반도체로 사업 확장', None),
    ('종목', '종목, 3분기 흑자전환', 'positive'),
    ('종목', '종목, 100억 수주 불발', 'caution'),
    ('종목', '종목, 역대 최대 손실', None),
    ('종목', '종목, 100억 공급계약 해지', 'caution'),
    ('종목', '삼성증권 "종목, 목표가 5만→6만원 상향"', 'positive'),
])
def test_classify_title(name, title, expected):
    assert classify_title(name, title) == expected


def _opinion(day, broker, target):
    return {'stck_bsop_date': day, 'mbcr_name': broker, 'hts_goal_prc': str(target)}


def test_reports_count_last_change_per_broker_and_skip_outliers():
    report = summarize_reports([
        _opinion('20261001', '삼성', 235000), _opinion('20261210', '삼성', 250000), _opinion('20261220', '삼성', 250000),
        _opinion('20261001', '신영', 400000), _opinion('20261215', '신영', 380000),
        _opinion('20261001', '미래에셋', 16000), _opinion('20261216', '미래에셋', 170000),
        _opinion('20260801', '키움', 100), _opinion('20260901', '키움', 120),
        _opinion('20261217', '한국투자', 0),
    ], END)
    assert (report['up'], report['down'], report['suspect']) == (1, 1, 1)
    assert report['latest_up'] == {'broker': '삼성', 'date': '2026-12-10', 'old': 235000, 'new': 250000}
    assert summarize_reports([], END)['total'] == 0
    assert summarize_reports(None, END) is None


def test_news_window_and_truncation():
    def article(stamp, title='종목, 100억 수주'):
        return {'stamp': pd.Timestamp(stamp), 'title': title, 'link': 'https://example.com'}
    news = summarize_news('종목', [article('2026-12-28 23:59'), article('2026-12-29'), article('2026-12-31 09:00')], END)
    assert news['positive_count'] == 2 and news['positive']['date'] == '2026-12-31'
    assert not news['truncated']
    assert summarize_news('종목', [article('2026-12-30')], END, capped=True)['truncated']
    assert summarize_news('종목', None, END) is None


def _day(foreign, institution, sign='5', diff='-500'):
    return [{'stck_bsop_date': '20261230', 'stck_clpr': '9500', 'prdy_vrss': diff, 'prdy_vrss_sign': sign,
             'frgn_ntby_tr_pbmn': foreign, 'orgn_ntby_tr_pbmn': institution}]


def test_day_uses_sign_and_treats_blank_as_unknown():
    assert summarize_day(_day('100', '200'), '2026-12-30') == {
        'foreign_eok': 1, 'institution_eok': 2, 'pension_eok': None, 'turnover_eok': None, 'change_pct': -5}
    assert summarize_day([{**_day('100', '200')[0], 'acml_tr_pbmn': '1945185208350'}], '2026-12-30')['turnover_eok'] == 19451.85
    assert summarize_day([{**_day('100', '200')[0], 'fund_ntby_tr_pbmn': '-150'}], '2026-12-30')['pension_eok'] == -1.5
    assert summarize_day(_day('', ''), '2026-12-30')['foreign_eok'] is None
    assert summarize_day(_day('1', '1'), None) is None


def _history(*amounts, first=30):
    return [{'stck_bsop_date': f'202612{first - i:02d}', 'frgn_ntby_tr_pbmn': str(f), 'orgn_ntby_tr_pbmn': str(o)}
            for i, (f, o) in enumerate(amounts)]


@pytest.mark.parametrize(('rows', 'expected'), [
    (_history((1, 1), (2, 3), (1, -1), (1, 1)), (2, False)),
    (_history((-1, -1), (-2, -3), (1, 1)), (2, False)),
    (_history((1, -1), (1, 1)), (0, False)),
    (_history((1, 1), (0, 1)), (1, False)),
    (_history((-5, -5), (1, 1), (1, 1), first=31), (2, False)),
    (_history((1, 1), (1, 1)), (2, False)),
    (_history(*[(1, 1)] * 30), (30, True)),
    (_history((1, 1), (1, 1))[::-1], (2, False)),
])
def test_joint_streak_counts_back_from_trade_date(rows, expected):
    assert joint_streak(rows, '2026-12-30') == expected


def _markets(codes):
    rows = [{'code': c, 'name': c, 'foreign_eok': 10.0, 'institution_eok': 5.0} for c in codes]
    return {'KOSPI': {'foreign_net_buy': [{**r, 'net_amount_eok': 10.0} for r in rows],
                      'institution_net_buy': [{**r, 'net_amount_eok': 5.0} for r in rows],
                      'foreign_net_sell': [], 'institution_net_sell': []}}


def _run(codes, fetch_days, fetch_opinions=lambda code: []):
    volumes = {c: {'daily': 2.0, 'days': ['2026-12-30']} for c in codes}
    get_days = guarded('일별 수급', fetch_days)
    days = {c: get_days(c) for c in codes}
    markets, _ = apply_daily_flow(_markets(codes), days, '2026-12-30')
    return build_highlights(markets, volumes, {c: [] for c in codes}, END, days, fetch_opinions)['KOSPI']


def test_daily_flow_replaces_amounts_drops_reversed_and_resorts():
    def rows(*codes):
        return [{'code': c, 'name': c, 'net_amount_eok': -9.0, 'foreign_eok': -9.0, 'institution_eok': 1.0} for c in codes]
    days = {'A': _day('5750', '-100'), 'B': _day('-100', '0'), 'C': _day('-300', '700'), 'D': None, 'E': _day('', '')}
    markets, excluded = apply_daily_flow({'KOSPI': {'foreign_net_sell': rows(*'ABCDE')}}, days, '2026-12-30')
    result = markets['KOSPI']['foreign_net_sell']
    assert [(r['code'], r['net_amount_eok'], r['flow_confirmed']) for r in result] == [
        ('D', -9, False), ('E', -9, False), ('C', -3, True), ('B', -1, True)]
    assert result[2]['institution_eok'] == 7
    assert excluded == {'KOSPI': {'foreign_net_sell': 1}}


def test_reversed_daily_flow_is_excluded():
    result = _run(['A', 'B'], lambda code: _day('-3618', '49140') if code == 'A' else _day('300', '200'))
    assert [c['code'] for c in result['cards']] == ['B']
    assert result['pool'] == 1
    assert result['cards'][0]['flow_confirmed'] and result['cards'][0]['foreign_eok'] == 3
    assert result['cards'][0]['joint_days'] == 1


def test_pension_amount_reaches_rows_and_cards():
    result = _run(['A'], lambda code: [{**_day('300', '200')[0], 'fund_ntby_tr_pbmn': '-50'}])
    assert result['cards'][0]['pension_eok'] == -0.5
    assert result['cards'][0]['institution_eok'] == 2


def test_cards_need_joint_flow_and_doubled_volume():
    def row(code, foreign, institution):
        return {'code': code, 'name': code, 'foreign_eok': foreign, 'institution_eok': institution, 'flow_confirmed': True}
    buys = [row('B1', 5.0, 5.0), row('B2', 5.0, 5.0)]
    sells = [row('S1', -1.0, -9.0), row('S2', -5.0, -5.0), row('S3', -5.0, 5.0), row('S4', -5.0, -5.0), row('S5', -5.0, -5.0)]
    markets = {'KOSPI': {'foreign_net_buy': buys, 'institution_net_buy': buys,
                         'foreign_net_sell': sells, 'institution_net_sell': []}}
    ratios = {'B1': 1.99, 'B2': 2.0, 'S1': 2.0, 'S2': 3.0, 'S3': 3.0, 'S4': 1.99}
    result = build_highlights(markets, {c: {'daily': v} for c, v in ratios.items()}, {}, END, {}, lambda code: [])['KOSPI']
    assert [c['code'] for c in result['cards']] == ['B2']
    assert [c['code'] for c in result['sell_cards']] == ['S2', 'S1']
    assert (result['sell_pool'], result['sell_qualified']) == (4, 2)


def test_other_signals_do_not_replace_doubled_volume():
    rows = [{'code': 'A', 'name': '종목', 'foreign_eok': 5.0, 'institution_eok': 5.0, 'flow_confirmed': True}]
    markets = {'KOSPI': {'foreign_net_buy': rows, 'institution_net_buy': rows,
                         'foreign_net_sell': [], 'institution_net_sell': []}}
    articles = {'A': [{'stamp': pd.Timestamp('2026-12-31'), 'title': '종목, 100억 수주', 'link': 'https://example.com'}]}
    for volumes in ({'A': {'daily': 1.99}}, {}):
        result = build_highlights(markets, volumes, articles, END, {}, lambda code: [])['KOSPI']
        assert (result['pool'], result['qualified'], result['cards']) == (1, 0, [])


def test_cards_order_by_volume_then_combined_amount_with_six_per_side():
    def rows(prefix, sign):
        return [{'code': f'{prefix}{i}', 'name': f'{prefix}{i}', 'foreign_eok': sign * (i + 1), 'institution_eok': sign * 5.0,
                 'flow_confirmed': True} for i in range(8)]
    buys, sells = rows('B', 1), rows('S', -1)
    markets = {'KOSPI': {'foreign_net_buy': buys, 'institution_net_buy': buys,
                         'foreign_net_sell': sells, 'institution_net_sell': sells}}
    ratios = [9.0, 2.0, 3.001, 3.004, 3.002, 2.5, 4.0, 2.1]
    volumes = {f'{p}{i}': {'daily': ratio} for p in 'BS' for i, ratio in enumerate(ratios)}
    result = build_highlights(markets, volumes, {}, END, {}, lambda code: [])['KOSPI']
    assert (result['qualified'], result['sell_qualified']) == (8, 8)
    assert [c['code'] for c in result['cards']] == ['B0', 'B6', 'B4', 'B3', 'B2', 'B5']
    assert [c['code'] for c in result['sell_cards']] == ['S0', 'S6', 'S4', 'S3', 'S2', 'S5']


def test_uncounted_day_and_malformed_rows_do_not_drop_cards():
    result = _run(['A'], lambda code: [{}] + _day('0', '0'), lambda code: [{'hts_goal_prc': '100'}])
    assert len(result['cards']) == 1
    assert not result['cards'][0]['flow_confirmed']
    assert result['cards'][0]['report']['total'] == 0


def test_lookup_failures_stay_unknown_and_stop_after_three():
    calls = []

    def broken(code):
        calls.append(code)
        raise RuntimeError('down')

    result = _run(list('ABCDEFGH'), broken, broken)
    assert len(calls) == 6
    assert result['qualified'] == 8 and len(result['cards']) == 6
    assert result['cards'][0]['signals']['report'] is None
    assert not result['cards'][0]['flow_confirmed']
