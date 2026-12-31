"""프로젝트 전역 설정값."""

# 유니버스: 시가총액 상위 N개 보통주만 스캔 (API 호출량/실행시간 제한)
UNIVERSE_SIZE = 300

# 관심도 집계 기간 (거래일 기준)
PERIODS = {
    '1d': 1,
    '1w': 5,
    '1m': 20,
}

# 각 기간별 상위 몇 종목을 대시보드에 노출할지
TOP_N = 20

# KIS 업종 코드 (순위 조회와 지수 일봉에 공통으로 사용)
MARKET_CODES = {'KOSPI': '0001', 'KOSDAQ': '1001'}

# 외국인(1)/기관계(2) × 순매수상위(0)/순매도상위(1) 조합 — KIS 가집계 API 그룹 키
FLOW_RANK_GROUPS = {
    'foreign_net_buy': ('1', '0'),
    'foreign_net_sell': ('1', '1'),
    'institution_net_buy': ('2', '0'),
    'institution_net_sell': ('2', '1'),
}

# 뉴스 추이선에 표시할 최근 일수
NEWS_TREND_DAYS = 7

# 수급 데이터 조회 시 넉넉히 받아올 달력일수 (휴장일 포함 여유분)
FLOW_LOOKBACK_CALENDAR_DAYS = 45

# 뉴스 언급량 집계 기준 최대 달력일수 (이보다 오래된 기사는 세지 않음)
NEWS_LOOKBACK_CALENDAR_DAYS = 30

# 네이버 뉴스 검색 API 한 번에 가져올 기사 수 (최대 100)
NEWS_DISPLAY_COUNT = 100

# 출처별로 받을 수 있는 최대 기사 수 (네이버: start 상한 1000, 구글 RSS: 100)
NEWS_NAVER_MAX_RESULTS = 1000
NEWS_GOOGLE_MAX_RESULTS = 100
