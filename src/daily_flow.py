"""장중 가집계 순위의 금액을 해당 거래일의 일별 집계로 바꿉니다."""


def to_number(value) -> float | None:
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def summarize_day(rows: list[dict] | None, day: str | None) -> dict | None:
    """일별 투자자 자료에서 해당 거래일의 순매수(억원)와 등락률을 꺼낸다. 미집계면 None."""
    row = next((r for r in rows or [] if day and r.get('stck_bsop_date') == day.replace('-', '')), None)
    if row is None:
        return None
    foreign, institution = to_number(row.get('frgn_ntby_tr_pbmn')), to_number(row.get('orgn_ntby_tr_pbmn'))
    close, diff = to_number(row.get('stck_clpr')), to_number(row.get('prdy_vrss'))
    change = None
    if close and diff is not None:
        diff = -abs(diff) if row.get('prdy_vrss_sign') in ('4', '5') else abs(diff)
        change = round(diff / (close - diff) * 100, 2)
    return {'foreign_eok': None if foreign is None else foreign / 100,
            'institution_eok': None if institution is None else institution / 100,
            'change_pct': change}


def apply_daily_flow(markets: dict, days: dict, flow_date: str | None) -> tuple[dict, dict]:
    """일별 집계가 있는 종목은 금액을 바꾸고, 순위의 매매 방향과 맞지 않으면 뺀다. 제외 수를 함께 반환한다."""
    result, excluded = {}, {}
    for market, groups in markets.items():
        result[market], excluded[market] = {}, {}
        for group, rows in groups.items():
            investor, _, side = group.split('_')
            sign = 1 if side == 'buy' else -1
            kept = []
            for row in rows:
                daily = summarize_day(days.get(row['code']), flow_date) or {}
                amounts = {key: daily.get(key) for key in ('foreign_eok', 'institution_eok')}
                # 둘 다 0이면 아직 집계되지 않은 당일 행일 수 있어 확정값으로 보지 않는다.
                confirmed = None not in amounts.values() and any(amounts.values())
                if confirmed:
                    row = {**row, **amounts, 'net_amount_eok': amounts[f'{investor}_eok']}
                    if sign * row['net_amount_eok'] <= 0:
                        continue
                kept.append({**row, 'flow_confirmed': confirmed})
            kept.sort(key=lambda r: -sign * r['net_amount_eok'])
            result[market][group] = kept
            excluded[market][group] = len(rows) - len(kept)
    return result, excluded
