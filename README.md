# stock-market-dashboard

외국인/기관 수급과 뉴스 언급량을 종합해 "오늘 시장에서 관심받는 종목"을 매일 밤 22:07(한국시간)에
자동으로 뽑아 보여주는 정적 웹 대시보드입니다. GitHub Actions가 주기적으로 데이터를 수집해
`docs/data.json`을 갱신하고, GitHub Pages가 `docs/`를 정적으로 서빙합니다.

## 구성
- `src/universe.py`: KRX 상장 종목 중 시가총액 상위 N개 보통주 유니버스 산출 (FinanceDataReader)
- `src/collectors/investor_flow.py`: 한국투자증권(KIS) Open API로 종목별 외국인/기관 순매수 수집
- `src/collectors/news.py`: 네이버 뉴스 검색 API로 종목별 최근 뉴스 언급량 수집
- `src/scoring.py`: 수급 + 뉴스 언급량을 1일/1주/1개월 기준으로 정규화해 "관심도 점수" 산출
- `src/build_dashboard.py`: 위 과정을 실행해 `docs/data.json` 생성 (메인 엔트리포인트)
- `data/top30_history.jsonl`: 신규 진입 비교용 거래일별 Top 30 종목코드 (거래일당 한 줄, 화면에서는 읽지 않음)
- `docs/`: GitHub Pages로 서빙되는 정적 프론트엔드 (바닐라 JS + Chart.js CDN)
- `.github/workflows/update.yml`: 매일 22:07(한국시간) 스케줄 실행 + `docs/data.json`, `data/top30_history.jsonl` 자동 커밋

## 로컬 실행
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # 값 채우기
python -m src.build_dashboard
```

## 필요한 환경변수 (로컬 `.env` 또는 GitHub Secrets)
| 변수 | 용도 | 발급처 |
|---|---|---|
| `KIS_APP_KEY` / `KIS_APP_SECRET` | 외국인/기관 수급 조회 | 한국투자증권 Open API (apiportal.koreainvestment.com) |
| `KIS_ENV` | `paper`(모의, 기본값) 또는 `real` | - |
| `NAVER_CLIENT_ID` / `NAVER_CLIENT_SECRET` | 뉴스 검색 | developers.naver.com |

## GitHub 연동 (추후 직접 진행)
1. 이 폴더로 새 GitHub 저장소(public)를 만들고 push
2. Settings → Secrets and variables → Actions 에 위 환경변수들을 등록
3. Settings → Pages 에서 Source를 `main` 브랜치 `/docs` 폴더로 설정
4. Actions 탭에서 `update.yml` 워크플로가 스케줄대로(또는 수동 실행으로) 도는지 확인

## 로드맵 (v1 이후)
- 증권사 리포트 스크래핑 추가 (공식 API 없음 — 네이버 금융 리서치/한경 컨센서스 등 파싱 필요)
- SNS(종목토론방 등) 언급량 추가
- 일자별 추이(history) 저장 및 시계열 차트
