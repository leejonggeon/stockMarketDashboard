"""한국투자증권(KIS) Open API로 종목별 일별 외국인/기관 순매수 데이터를 가져옵니다.

사전 준비: 환경변수 KIS_APP_KEY, KIS_APP_SECRET 설정. KIS_ENV로 'paper'(모의, 기본값)
또는 'real'(실전) 서버를 선택합니다.

KIS API는 호출 1회당 최근 약 30거래일치만 반환하므로, 필요한 기간을 채울 때까지
날짜를 거슬러 올라가며 여러 번 호출합니다. GitHub Actions는 매 실행마다 새 VM이라
디스크 캐시 효과가 없으므로, 토큰만 실행 중에 메모리 캐싱해 재사용합니다.
"""
import os
import time
from datetime import date, timedelta

import pandas as pd
import requests

_BASE_URLS = {
    'real': 'https://openapi.koreainvestment.com:9443',
    'paper': 'https://openapivts.koreainvestment.com:29443',
}
_TR_ID = 'FHPTJ04160001'  # 종목별 투자자매매동향(일별)
_RANKING_TR_ID = 'FHPTJ04400000'  # 국내기관_외국인 매매종목가집계(순매수/순매도 상위)

_COLUMN_MAP = {
    'frgn_ntby_qty': 'ForeignNetBuy',
    'orgn_ntby_qty': 'InstNetBuy',
}
FLOW_COLUMNS = list(_COLUMN_MAP.values())

_token_cache: dict = {}
_http = requests.Session()


def fetch_daily_volumes(code: str, cutoff: date) -> list[dict]:
    # 한 번에 최대 100개만 오므로 약 98거래일인 145일을 요청한다.
    return _fetch_chart(code, cutoff, 'D', 145)


def fetch_weekly_bars(code: str, cutoff: date) -> list[dict]:
    return _fetch_chart(code, cutoff, 'W', 420)


def _fetch_chart(code: str, cutoff: date, period: str, lookback_days: int) -> list[dict]:
    resp = _request_with_retry(
        f'{_base_url()}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice',
        {'authorization': f'Bearer {_get_token()}', 'appkey': os.environ['KIS_APP_KEY'],
         'appsecret': os.environ['KIS_APP_SECRET'], 'tr_id': 'FHKST03010100', 'custtype': 'P'},
        {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code,
         'FID_INPUT_DATE_1': (cutoff - timedelta(days=lookback_days)).strftime('%Y%m%d'),
         'FID_INPUT_DATE_2': cutoff.strftime('%Y%m%d'), 'FID_PERIOD_DIV_CODE': period,
         # 0은 수정주가로, 액면분할 전후의 가격과 거래량을 비교할 수 있다.
         'FID_ORG_ADJ_PRC': '0'},
    )
    body = resp.json()
    if body.get('rt_cd') != '0':
        raise RuntimeError(f"KIS {'일봉' if period == 'D' else '주봉'} 조회 실패: {body.get('msg_cd')}")
    return body['output2']


def fetch_index_bars(index_code: str, cutoff: date) -> list[dict]:
    """시장 지수의 최근 일봉을 가져옵니다. 한 번에 최대 50거래일이 옵니다."""
    body = _request_with_retry(
        f'{_base_url()}/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice',
        {'authorization': f'Bearer {_get_token()}', 'appkey': os.environ['KIS_APP_KEY'],
         'appsecret': os.environ['KIS_APP_SECRET'], 'tr_id': 'FHKUP03500100', 'custtype': 'P'},
        {'FID_COND_MRKT_DIV_CODE': 'U', 'FID_INPUT_ISCD': index_code,
         'FID_INPUT_DATE_1': (cutoff - timedelta(days=90)).strftime('%Y%m%d'),
         'FID_INPUT_DATE_2': cutoff.strftime('%Y%m%d'), 'FID_PERIOD_DIV_CODE': 'D'},
    ).json()
    if body.get('rt_cd') != '0':
        raise RuntimeError(f"KIS 지수 일봉 조회 실패: {body.get('msg_cd')}")
    return body['output2']


def _base_url() -> str:
    return _BASE_URLS[os.environ.get('KIS_ENV', 'paper')]


def fetch_opinions(code: str, end: date, max_attempts: int = 5) -> list[dict]:
    """최근 180일의 증권사 투자의견·목표가 목록을 가져옵니다."""
    body = _request_with_retry(
        f'{_base_url()}/uapi/domestic-stock/v1/quotations/invest-opinion',
        {'authorization': f'Bearer {_get_token()}', 'appkey': os.environ['KIS_APP_KEY'],
         'appsecret': os.environ['KIS_APP_SECRET'], 'tr_id': 'FHKST663300C0', 'custtype': 'P'},
        {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_COND_SCR_DIV_CODE': '16633', 'FID_INPUT_ISCD': code,
         'FID_INPUT_DATE_1': (end - timedelta(days=180)).strftime('00%Y%m%d'),
         'FID_INPUT_DATE_2': end.strftime('00%Y%m%d')},
        max_attempts,
    ).json()
    if body.get('rt_cd') != '0':
        raise RuntimeError(f"KIS 투자의견 조회 실패: {body.get('msg_cd')}")
    return body.get('output') or []


def fetch_investor_days(code: str, day: str | None = None, max_attempts: int = 5) -> list[dict]:
    endpoint = 'investor-trade-by-stock-daily' if day else 'inquire-investor'
    params = {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code}
    if day:
        params.update(FID_INPUT_DATE_1=day, FID_ORG_ADJ_PRC='', FID_ETC_CLS_CODE='')
    body = _request_with_retry(f'{_base_url()}/uapi/domestic-stock/v1/quotations/{endpoint}',
        {'authorization': f'Bearer {_get_token()}', 'appkey': os.environ['KIS_APP_KEY'],
         'appsecret': os.environ['KIS_APP_SECRET'], 'tr_id': _TR_ID if day else 'FHKST01010900', 'custtype': 'P'}, params, max_attempts).json()
    if body.get('rt_cd') != '0':
        raise RuntimeError(f"{code} 투자자별 수급 조회 실패: {body.get('msg_cd')}")
    return body['output2' if day else 'output']


def _get_token() -> str:
    if _token_cache.get('expires_at', 0) > time.time() + 60:
        return _token_cache['access_token']

    resp = requests.post(
        f'{_base_url()}/oauth2/tokenP',
        headers={'Content-Type': 'application/json'},
        json={
            'grant_type': 'client_credentials',
            'appkey': os.environ['KIS_APP_KEY'],
            'appsecret': os.environ['KIS_APP_SECRET'],
        },
        timeout=15,
    )
    resp.raise_for_status()
    body = resp.json()
    _token_cache['access_token'] = body['access_token']
    _token_cache['expires_at'] = time.time() + body.get('expires_in', 86400)
    return _token_cache['access_token']


def _request_with_retry(url: str, headers: dict, params: dict, max_attempts: int = 5) -> requests.Response:
    """5xx(서버 일시 오류)는 지수 백오프로 재시도하고, 4xx(인증/요청 오류)는 재시도해도
    소용없으므로 그대로 예외를 올린다.
    """
    for attempt in range(max_attempts):
        try:
            resp = _http.get(url, headers=headers, params=params, timeout=15)
            resp.raise_for_status()
            return resp
        except requests.exceptions.HTTPError as exc:
            if exc.response is not None and exc.response.status_code < 500:
                raise
            if attempt == max_attempts - 1:
                raise
            time.sleep(2 ** attempt)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            if attempt == max_attempts - 1:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError('unreachable')  # max_attempts >= 1 이면 위 루프에서 반드시 반환/예외 발생


def _fetch_chunk(code: str, as_of_date: str, max_attempts: int = 5) -> pd.DataFrame:
    """as_of_date(YYYYMMDD) 기준 최근 거래일들의 투자자별 순매수 데이터를 가져옵니다."""
    headers = {
        'Content-Type': 'application/json; charset=utf-8',
        'authorization': f'Bearer {_get_token()}',
        'appkey': os.environ['KIS_APP_KEY'],
        'appsecret': os.environ['KIS_APP_SECRET'],
        'tr_id': _TR_ID,
        'custtype': 'P',
    }
    params = {
        'FID_COND_MRKT_DIV_CODE': 'J',
        'FID_INPUT_ISCD': code,
        'FID_INPUT_DATE_1': as_of_date,
        'FID_ORG_ADJ_PRC': '',
        'FID_ETC_CLS_CODE': '',
    }
    resp = _request_with_retry(
        f'{_base_url()}/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily',
        headers, params, max_attempts,
    )

    rows = resp.json().get('output2', [])
    if not rows:
        return pd.DataFrame(columns=FLOW_COLUMNS)

    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df['stck_bsop_date'], format='%Y%m%d')
    df.index.name = 'Date'
    for raw_col, new_col in _COLUMN_MAP.items():
        df[new_col] = pd.to_numeric(df[raw_col], errors='coerce')
    return df[FLOW_COLUMNS].sort_index()


def load_investor_flow(code: str, end: str, lookback_calendar_days: int, sleep_sec: float = 0.3) -> pd.DataFrame:
    """종목 하나의 최근 `lookback_calendar_days`일간 외국인/기관 순매수 수량을 가져옵니다.

    KIS 응답이 한 번에 ~30거래일만 와서, 필요한 범위를 채울 때까지 과거로 거슬러 올라가며
    반복 호출한다.
    """
    end_ts = pd.Timestamp(end)
    start_ts = end_ts - pd.Timedelta(days=lookback_calendar_days)

    chunks = []
    cursor = end_ts
    while True:
        chunk = _fetch_chunk(code, cursor.strftime('%Y%m%d'))
        if chunk.empty:
            break
        chunks.append(chunk)
        chunk_min = chunk.index.min()
        if chunk_min <= start_ts:
            break
        cursor = chunk_min - pd.Timedelta(days=1)
        time.sleep(sleep_sec)

    if not chunks:
        return pd.DataFrame(columns=FLOW_COLUMNS)

    merged = pd.concat(chunks)
    merged = merged[~merged.index.duplicated(keep='last')].sort_index()
    return merged.loc[start_ts:end_ts]


def fetch_flow_ranking(investor_type: str, rank_sort: str, max_attempts: int = 5, *, market_code: str = '0000') -> pd.DataFrame:
    """외국인(1)/기관계(2)의 순매수상위(0)/순매도상위(1) 종목을 1회 호출로 가져옵니다.

    HTS [0440] 외국인/기관 매매종목 가집계 화면과 동일한 "국내기관_외국인 매매종목가집계"
    API(장중 당일 집계 스냅샷). 전 종목이 아닌 상위 랭킹만 반환한다.
    """
    headers = {
        'Content-Type': 'application/json; charset=utf-8',
        'authorization': f'Bearer {_get_token()}',
        'appkey': os.environ['KIS_APP_KEY'],
        'appsecret': os.environ['KIS_APP_SECRET'],
        'tr_id': _RANKING_TR_ID,
        'custtype': 'P',
    }
    params = {
        'FID_COND_MRKT_DIV_CODE': 'V',
        'FID_COND_SCR_DIV_CODE': '16449',
        'FID_INPUT_ISCD': market_code,
        'FID_DIV_CLS_CODE': '1',
        'FID_RANK_SORT_CLS_CODE': rank_sort,
        'FID_ETC_CLS_CODE': investor_type,
    }
    resp = _request_with_retry(
        f'{_base_url()}/uapi/domestic-stock/v1/quotations/foreign-institution-total',
        headers, params, max_attempts,
    )

    body = resp.json()
    if body.get('rt_cd') != '0':
        raise RuntimeError(f"KIS 순거래대금 조회 실패: {body.get('msg_cd')}")
    rows = body['output']
    columns = ['code', 'name', 'net_amount_eok', 'foreign_eok', 'institution_eok', 'pension_eok']
    if not rows:
        return pd.DataFrame(columns=columns)

    df = pd.DataFrame(rows)
    # KIS 가집계 거래대금은 백만원 단위이며 100백만원이 1억원이다.
    for key, raw in [('foreign_eok', 'frgn_ntby_tr_pbmn'), ('institution_eok', 'orgn_ntby_tr_pbmn'),
                     ('pension_eok', 'fund_ntby_tr_pbmn')]:
        df[key] = pd.to_numeric(df.get(raw), errors='coerce') / 100
    df['net_amount_eok'] = df['foreign_eok' if investor_type == '1' else 'institution_eok']
    df = df.dropna(subset=['net_amount_eok']).sort_values('net_amount_eok', ascending=rank_sort == '1', kind='stable')
    df = df.astype(object).where(df.notna(), None)
    return df.rename(columns={'mksc_shrn_iscd': 'code', 'hts_kor_isnm': 'name'})[columns].head(30)
