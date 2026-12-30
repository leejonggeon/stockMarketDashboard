"""한국투자증권(KIS) Open API로 종목별 일별 외국인/기관 순매수 데이터를 가져옵니다.

사전 준비: 환경변수 KIS_APP_KEY, KIS_APP_SECRET 설정. KIS_ENV로 'paper'(모의, 기본값)
또는 'real'(실전) 서버를 선택합니다.

KIS API는 호출 1회당 최근 약 30거래일치만 반환하므로, 필요한 기간을 채울 때까지
날짜를 거슬러 올라가며 여러 번 호출합니다. GitHub Actions는 매 실행마다 새 VM이라
디스크 캐시 효과가 없으므로, 토큰만 실행 중에 메모리 캐싱해 재사용합니다.
"""
import os
import time

import pandas as pd
import requests

_BASE_URLS = {
    'real': 'https://openapi.koreainvestment.com:9443',
    'paper': 'https://openapivts.koreainvestment.com:29443',
}
_TR_ID = 'FHPTJ04160001'  # 종목별 투자자매매동향(일별)

_COLUMN_MAP = {
    'frgn_ntby_qty': 'ForeignNetBuy',
    'orgn_ntby_qty': 'InstNetBuy',
}
FLOW_COLUMNS = list(_COLUMN_MAP.values())

_token_cache: dict = {}


def _base_url() -> str:
    return _BASE_URLS[os.environ.get('KIS_ENV', 'paper')]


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


def _fetch_chunk(code: str, as_of_date: str, max_attempts: int = 5) -> pd.DataFrame:
    """as_of_date(YYYYMMDD) 기준 최근 거래일들의 투자자별 순매수 데이터를 가져옵니다.

    5xx(서버 일시 오류)는 지수 백오프로 재시도하고, 4xx(인증/요청 오류)는 재시도해도
    소용없으므로 그대로 예외를 올린다.
    """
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
    resp = None
    for attempt in range(max_attempts):
        try:
            resp = requests.get(
                f'{_base_url()}/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily',
                headers=headers, params=params, timeout=15,
            )
            resp.raise_for_status()
            break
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
