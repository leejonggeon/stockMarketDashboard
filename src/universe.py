"""시가총액 상위 종목 유니버스를 산출합니다."""
import re

import pandas as pd
import FinanceDataReader as fdr

from src.config import UNIVERSE_SIZE

# 우선주(...우, ...2우B 등) 이름 패턴 — 코드 끝자리가 0이 아닌 경우만 우선주로 판정해
# 이름이 우연히 '우'로 끝나는 보통주(성우, 이오플로우 등)를 오인하지 않는다.
_PREFERRED_RE = re.compile(r'\d*우[A-Z]?$')

# 정상 종목 소속부가 아닌(관리종목/SPAC 등) 라벨 — 코스닥은 정상 종목도 소속부가 채워져
# 있어 Dept.isna()로는 못 거르므로 실제 제외 라벨을 직접 나열한다.
_EXCLUDED_DEPT = {
    'SPAC(소속부없음)', '관리종목(소속부없음)', '투자주의환기종목(소속부없음)', '외국기업(소속부없음)',
}

_MARKET_ALIASES = {'KOSPI', 'KOSDAQ', 'KOSDAQ GLOBAL'}


def _is_preferred(code: str, name: str) -> bool:
    return bool(_PREFERRED_RE.search(name)) and code[-1] != '0'


def get_universe(size: int = UNIVERSE_SIZE) -> pd.DataFrame:
    """시가총액 상위 `size`개 보통주를 반환한다. 컬럼: Code, Name, Marcap."""
    listing = fdr.StockListing('KRX')
    listing = listing[listing['Market'].isin(_MARKET_ALIASES)]
    if 'Dept' in listing.columns:
        listing = listing[~listing['Dept'].isin(_EXCLUDED_DEPT)]
    listing = listing[~listing.apply(lambda r: _is_preferred(r['Code'], r['Name']), axis=1)]
    listing = listing.dropna(subset=['Marcap']).sort_values('Marcap', ascending=False)
    return listing[['Code', 'Name', 'Marcap']].head(size).reset_index(drop=True)
