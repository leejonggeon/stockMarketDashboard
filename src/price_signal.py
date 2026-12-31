"""일봉·주봉 종가로 전고점 돌파, 전저점 붕괴, 신고가·신저가를 판단합니다."""
from datetime import date, datetime, timedelta

PIVOT_SPAN = 5
DAY_WINDOW = 60
WEEK_WINDOW = 52


def _bars(rows: list[dict], cutoff: date) -> list[tuple[date, int, int, int]]:
    bars = {}
    for row in rows:
        if not row.get('stck_bsop_date'):
            continue
        day = datetime.strptime(row['stck_bsop_date'], '%Y%m%d').date()
        prices = [int(row.get(key) or 0) for key in ('stck_hgpr', 'stck_lwpr', 'stck_clpr')]
        # 거래정지일은 고가·저가가 0으로 올 수 있다.
        if day <= cutoff and min(prices) > 0:
            bars[day] = (day, *prices)
    return [bars[day] for day in sorted(bars)]


def _last_pivot(peaks: list[int]) -> int | None:
    for i in range(len(peaks) - 1 - PIVOT_SPAN, PIVOT_SPAN - 1, -1):
        if peaks[i] > max(peaks[i - PIVOT_SPAN:i] + peaks[i + 1:i + PIVOT_SPAN + 1]):
            return i
    return None


def price_signals(daily_rows: list[dict], weekly_rows: list[dict] | None, cutoff: date) -> dict | None:
    daily = _bars(daily_rows, cutoff)
    if len(daily) < 2:
        return None
    last_day = daily[-1][0]
    monday = last_day - timedelta(days=last_day.weekday())
    # 진행 중인 주봉은 마감 전 가격이 섞일 수 있어 일봉 종가로 대신한다.
    weekly = [bar for bar in _bars(weekly_rows or [], cutoff) if bar[0] < monday]

    signals = []
    for side, sign, column in (('up', 1, 1), ('down', -1, 2)):
        # 저점은 부호를 뒤집어 고점과 같은 비교식을 쓴다.
        peaks = [sign * bar[column] for bar in daily]
        previous, close = (sign * bar[3] for bar in daily[-2:])

        pivot = _last_pivot(peaks)
        if pivot is not None and previous <= peaks[pivot] < close:
            signals.append({'kind': 'pivot', 'side': side,
                            'date': daily[pivot][0].isoformat(), 'price': daily[pivot][column]})

        if (len(peaks) >= DAY_WINDOW + 2 and close > max(peaks[-DAY_WINDOW - 1:-1])
                and previous <= max(peaks[-DAY_WINDOW - 2:-2])):
            signals.append({'kind': 'day60', 'side': side})

        week_peaks = [sign * bar[column] for bar in weekly]
        if len(week_peaks) >= WEEK_WINDOW and close > max(week_peaks[-WEEK_WINDOW:]):
            kept = (len(week_peaks) > WEEK_WINDOW
                    and sign * weekly[-1][3] > max(week_peaks[-WEEK_WINDOW - 1:-1]))
            signals.append({'kind': 'week52', 'side': side, 'kept': kept})
    return {'date': last_day.isoformat(), 'signals': signals}
