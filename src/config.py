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

# 수급 데이터 조회 시 넉넉히 받아올 달력일수 (휴장일 포함 여유분)
FLOW_LOOKBACK_CALENDAR_DAYS = 45

# 뉴스 언급량 집계 기준 최대 달력일수 (이보다 오래된 기사는 세지 않음)
NEWS_LOOKBACK_CALENDAR_DAYS = 30

# 네이버 뉴스 검색 API 한 번에 가져올 기사 수 (최대 100)
NEWS_DISPLAY_COUNT = 100
