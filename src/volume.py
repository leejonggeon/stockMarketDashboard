from datetime import date, datetime, time, timedelta, timezone

KST = timezone(timedelta(hours=9))


def closed_bar_cutoff(end: date, now: datetime) -> date:
    local = now.astimezone(KST)
    # 시간외 거래와 지연 마감을 고려해 저녁 갱신에서 당일 일봉을 사용한다.
    latest = local.date() if local.time() >= time(18, 30) else local.date() - timedelta(days=1)
    return min(end, latest)


def volume_signal(rows: list[dict], cutoff: date) -> dict:
    bars = {}
    for row in rows:
        raw = row.get('stck_bsop_date', '')
        if not raw:
            continue
        day = datetime.strptime(raw, '%Y%m%d').date()
        if day > cutoff or day.weekday() >= 5:
            continue
        value = str(row.get('acml_vol', '')).strip()
        bars[day] = int(value) if value.isdecimal() else None

    days = sorted(bars)[-25:]
    values = [bars[day] for day in days]

    def ratio(recent, baseline, n, m):
        if len(recent) != n or len(baseline) != m or None in recent + baseline or not sum(baseline):
            return None
        return (sum(recent) / n) / (sum(baseline) / m)

    return {'days': [day.isoformat() for day in days], 'values': values,
            'daily': ratio(values[-1:], values[-6:-1], 1, 5),
            'weekly': ratio(values[-5:], values[-25:-5], 5, 20)}