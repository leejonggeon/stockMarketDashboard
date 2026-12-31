"""동시 순매수 종목 중 체크할 종목을 규칙으로 고릅니다. 신호는 점수로 합산하지 않습니다."""
import re
import sys
from datetime import date, timedelta

MIN_SIGNALS = 2
MAX_CARDS = 6
VOLUME_SURGE = 1.5
REPORT_DAYS = 30
NEWS_DAYS = 3

_WORD = '0-9A-Za-z가-힣'
_POSITIVE = re.compile(
    r'수주(?!\s*잔고)|공급\s?계약|흑자\s?(?:전환|기록|달성)|(?:사상|역대)\s?최대|최대\s?실적|호실적|어닝\s?서프라이즈|기술\s?수출'
    r'|품목\s?허가|판매\s?허가|허가\s?획득|FDA.{0,8}승인|임상.{0,8}승인'
    r'|자사주.{0,8}(?:매입|소각)|목표(?:주)?가.{0,8}(?:상향|↑)'
)
_CANCEL = r'해지(?![가-힣])|계약.{0,6}해지'
# 금액이 바뀐 계약(10조→1조)은 증액인지 알 수 없어 호재가 아니라 주의로 본다.
_CONTRACT_CHANGE = r'계약.*\d.*→|→.*계약'
_EXCLUDE = re.compile(
    f'{_CANCEL}|{_CONTRACT_CHANGE}|정정|취소|철회|급락|하락|약세|적자|우려|소송|지연|실패|반려|정지|불허|만료|감소|하향|축소'
    '|신청|채용|연봉|족쇄|불발|무산|손실|과징금|중단'
)
_CAUTION = re.compile(
    f'{_CANCEL}|{_CONTRACT_CHANGE}|정정|취소|철회|소송|급락|적자|하향|축소|불허|반려|거래정지|유상증자|횡령|배임|불발|무산|과징금|중단'
)
_DISCOUNT_NARROWING = re.compile(r'할인(?:율|폭)?\s*축소')


def _name_pattern(name: str, particles: str) -> re.Pattern:
    return re.compile(rf'(?<![{_WORD}]){re.escape(name)}(?=(?:{particles})?(?![{_WORD}]))')


def classify_title(name: str, title: str) -> str | None:
    title = _DISCOUNT_NARROWING.sub('', title)
    # '와/과/에'가 붙으면 계약 상대방인 경우가 많아 호재 후보로 보지 않는다.
    subject = _name_pattern(name, '은|는|이|가|의|도').search(title)
    if subject and _POSITIVE.search(title, subject.end()) and not _EXCLUDE.search(title):
        return 'positive'
    if _name_pattern(name, '은|는|이|가|의|도|와|과|에|을|를').search(title) and _CAUTION.search(title):
        return 'caution'
    return None


def summarize_news(name: str, articles: list[dict] | None, end: date, capped: bool = False) -> dict | None:
    if articles is None:
        return None
    since = end - timedelta(days=NEWS_DAYS - 1)
    result = {'positive': None, 'positive_count': 0, 'caution': None, 'caution_count': 0,
              'truncated': capped and min(a['stamp'] for a in articles).date() >= since}
    for article in sorted(articles, key=lambda a: a['stamp'], reverse=True):
        if not since <= article['stamp'].date() <= end:
            continue
        kind = classify_title(name, article['title'])
        if kind is None:
            continue
        result[f'{kind}_count'] += 1
        if result[kind] is None:
            result[kind] = {'title': article['title'], 'link': article['link'],
                            'date': article['stamp'].date().isoformat()}
    return result


def _number(value) -> float | None:
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def summarize_reports(opinions: list[dict] | None, end: date) -> dict | None:
    """증권사별로 최근 30일의 마지막 목표가 변경 1건만 상향·하향으로 센다."""
    if opinions is None:
        return None
    opinions = [r for r in opinions if r.get('stck_bsop_date') and r.get('mbcr_name')]
    since = (end - timedelta(days=REPORT_DAYS)).strftime('%Y%m%d')
    by_broker: dict[str, list[tuple[str, float]]] = {}
    for row in sorted(opinions, key=lambda r: r['stck_bsop_date']):
        target = _number(row.get('hts_goal_prc'))
        if target:
            by_broker.setdefault(row['mbcr_name'].strip(), []).append((row['stck_bsop_date'], target))

    result = {'total': len(opinions), 'recent': sum(r['stck_bsop_date'] >= since for r in opinions),
              'up': 0, 'down': 0, 'suspect': 0, 'latest_up': None}
    ups = []
    for broker, targets in by_broker.items():
        changes = [(day, old, new) for (_, old), (day, new) in zip(targets, targets[1:])
                   if day >= since and old != new]
        if not changes:
            continue
        day, old, new = changes[-1]
        # 액면 변경이나 원본 오입력으로 보이는 급변은 상향·하향으로 세지 않는다.
        if not 0.5 <= new / old <= 2:
            result['suspect'] += 1
        elif new < old:
            result['down'] += 1
        else:
            result['up'] += 1
            ups.append({'broker': broker, 'date': f'{day[:4]}-{day[4:6]}-{day[6:]}', 'old': old, 'new': new})
    if ups:
        result['latest_up'] = max(ups, key=lambda u: u['date'])
    return result


def summarize_day(rows: list[dict] | None, day: str | None) -> dict | None:
    """일별 투자자 자료에서 해당 거래일의 순매수(억원)와 등락률을 꺼낸다. 미집계면 None."""
    row = next((r for r in rows or [] if day and r.get('stck_bsop_date') == day.replace('-', '')), None)
    if row is None:
        return None
    foreign, institution = _number(row.get('frgn_ntby_tr_pbmn')), _number(row.get('orgn_ntby_tr_pbmn'))
    close, diff = _number(row.get('stck_clpr')), _number(row.get('prdy_vrss'))
    change = None
    if close and diff is not None:
        diff = -abs(diff) if row.get('prdy_vrss_sign') in ('4', '5') else abs(diff)
        change = round(diff / (close - diff) * 100, 2)
    return {'foreign_eok': None if foreign is None else foreign / 100,
            'institution_eok': None if institution is None else institution / 100,
            'change_pct': change}


def _guarded(label: str, fetch):
    """연속 3회 실패하면 남은 조회를 건너뛰어 장애가 빌드 시간을 잡아먹지 않게 한다."""
    failures = 0

    def call(code: str):
        nonlocal failures
        if failures >= 3:
            return None
        try:
            value = fetch(code)
        except Exception as exc:
            failures += 1
            print(f'[경고] {code} {label} 조회 실패: {type(exc).__name__}', file=sys.stderr)
            return None
        failures = 0
        return value

    return call


def build_highlights(markets: dict, volumes: dict, articles: dict, end: date, flow_date: str | None,
                     fetch_days, fetch_opinions) -> dict:
    """articles는 {code: 기사 목록 또는 None(조회 실패)}이다."""
    get_days = _guarded('일별 수급', fetch_days)
    get_opinions = _guarded('투자의견', fetch_opinions)
    result = {}
    for market, groups in markets.items():
        foreign = {r['code']: r for r in groups['foreign_net_buy']}
        institution = {r['code']: r for r in groups['institution_net_buy']}
        pool = [r for r in {**institution, **foreign}.values()
                if (r['foreign_eok'] or 0) > 0 and (r['institution_eok'] or 0) > 0]
        qualified, reversed_count = [], 0
        for row in pool:
            code = row['code']
            days = get_days(code)
            daily = summarize_day(days, flow_date)
            # 둘 다 0이면 아직 집계되지 않은 당일 행일 수 있어 확정값으로 보지 않는다.
            confirmed = (bool(daily) and None not in (daily['foreign_eok'], daily['institution_eok'])
                         and any((daily['foreign_eok'], daily['institution_eok'])))
            amounts = daily if confirmed else row
            if confirmed and min(amounts['foreign_eok'], amounts['institution_eok']) <= 0:
                reversed_count += 1
                continue

            volume = volumes.get(code) or {}
            ratio = volume.get('daily')
            volume_date = (volume.get('days') or [None])[-1]
            report = summarize_reports(get_opinions(code), end)
            news = summarize_news(row['name'], articles.get(code), end, bool(row.get('news_capped')))
            signals = {
                'flow': code in foreign and code in institution,
                'volume': None if ratio is None else ratio >= VOLUME_SURGE,
                'report': None if report is None else report['up'] > report['down'],
                'news': None if news is None else news['positive'] is not None,
            }
            if sum(v is True for v in signals.values()) < MIN_SIGNALS:
                continue
            qualified.append({
                'code': code, 'name': row['name'], 'signals': signals,
                'foreign_eok': amounts['foreign_eok'], 'institution_eok': amounts['institution_eok'],
                'flow_confirmed': confirmed,
                'volume_ratio': ratio, 'volume_date': volume_date,
                'change_pct': (summarize_day(days, volume_date) or {}).get('change_pct'),
                'report': report, 'news': news,
            })
        qualified.sort(key=lambda c: (-sum(v is True for v in c['signals'].values()),
                                      -min(c['foreign_eok'], c['institution_eok']), c['code']))
        result[market] = {'pool': len(pool), 'reversed': reversed_count,
                          'qualified': len(qualified), 'cards': qualified[:MAX_CARDS]}
    return result
