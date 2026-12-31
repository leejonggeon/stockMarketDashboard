"""신호가 나온 종목을 거래일별로 기록하고, 5·20거래일 뒤 수익률을 시장 지수와 비교합니다."""
import json
import sys
from datetime import date
from pathlib import Path

from src.collectors.investor_flow import fetch_daily_volumes, fetch_index_bars
from src.config import MARKET_CODES
from src.highlights import VOLUME_SURGE, guarded

HISTORY_PATH = Path(__file__).resolve().parent.parent / 'data' / 'signal_history.jsonl'
HORIZONS = (5, 20)
KINDS = ('card_buy', 'joint_buy', 'pivot_up', 'day60_up', 'week52_up', 'surge',
         'card_sell', 'joint_sell', 'pivot_down', 'day60_down', 'week52_down')


def load_history(path: Path = HISTORY_PATH) -> dict[str, dict]:
    if not path.exists():
        return {}
    records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]
    return {r['date']: {'signals': r['signals'], 'returns': r['returns']} for r in records}


def save_history(history: dict[str, dict], path: Path = HISTORY_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        ''.join(json.dumps({'date': day, **history[day]}, separators=(',', ':')) + '\n' for day in sorted(history)),
        encoding='utf-8', newline='\n',
    )


def collect_signals(data: dict, trade_date: str) -> dict[str, dict[str, list[str]]]:
    result = {}
    for market, groups in data['markets'].items():
        found = {kind: set() for kind in KINDS}
        for row in (row for rows in groups.values() for row in rows):
            code = row['code']
            breakout = data['breakouts'].get(code)
            if breakout and breakout['date'] == trade_date:
                for signal in breakout['signals']:
                    if not signal.get('kept'):
                        found[f"{signal['kind']}_{signal['side']}"].add(code)
            volume = data['volumes'].get(code)
            if volume and volume['days'][-1:] == [trade_date] and (volume['daily'] or 0) >= VOLUME_SURGE:
                found['surge'].add(code)
            if row['flow_confirmed']:
                amounts = row['foreign_eok'], row['institution_eok']
                if min(amounts) > 0:
                    found['joint_buy'].add(code)
                elif max(amounts) < 0:
                    found['joint_sell'].add(code)
        cards = (data['highlights'] or {}).get(market, {})
        found['card_buy'].update(card['code'] for card in cards.get('cards', []))
        found['card_sell'].update(card['code'] for card in cards.get('sell_cards', []))
        result[market] = {kind: sorted(codes) for kind, codes in found.items() if codes}
    return result


def _prices(rows: list[dict], open_key: str, close_key: str) -> dict[str, tuple[float, float]]:
    prices = {}
    for row in rows:
        day = row.get('stck_bsop_date')
        if day:
            opened, closed = float(row.get(open_key) or 0), float(row.get(close_key) or 0)
            # 거래정지일은 시가가 0으로 올 수 있다.
            if opened > 0 and closed > 0:
                prices[f'{day[:4]}-{day[4:6]}-{day[6:]}'] = opened, closed
    return prices


def _change(prices: dict[str, tuple[float, float]], start: str, end: str) -> float | None:
    if start not in prices or end not in prices:
        return None
    return round((prices[end][1] / prices[start][0] - 1) * 100, 2)


def fill_returns(history: dict[str, dict], index_rows: dict[str, list[dict]], get_bars) -> None:
    """만기가 된 기록에 다음 거래일 시가 대비 수익률을 채운다. 조회에 실패한 종목은 다음 실행에서 다시 시도한다."""
    index = {market: _prices(rows, 'bstp_nmix_oprc', 'bstp_nmix_prpr') for market, rows in index_rows.items()}
    days = sorted(set.intersection(*(set(prices) for prices in index.values())))
    for day, record in history.items():
        if day not in days:
            continue
        position = days.index(day)
        for horizon in HORIZONS:
            if position + horizon >= len(days):
                continue
            start, end = days[position + 1], days[position + horizon]
            result = record['returns'].setdefault(str(horizon), {'end': end, 'index': {}, 'stocks': {}})
            for market, kinds in record['signals'].items():
                result['index'][market] = _change(index[market], start, end)
                for code in sorted(set().union(*kinds.values()) - result['stocks'].keys()):
                    bars = get_bars(code)
                    if bars is not None:
                        result['stocks'][code] = _change(_prices(bars, 'stck_oprc', 'stck_clpr'), start, end)


def _summarize_kind(history: dict[str, dict], kind: str, horizon: int) -> dict | None:
    pairs, excluded, busy_until = [], 0, {}
    for day in sorted(history):
        result = history[day]['returns'].get(str(horizon))
        if not result:
            continue
        for market, kinds in history[day]['signals'].items():
            for code in kinds.get(kind, []):
                # 며칠 연속 나온 같은 신호를 겹쳐 세면 한 종목의 결과가 부풀려진다.
                if code not in result['stocks'] or day < busy_until.get(code, ''):
                    continue
                busy_until[code] = result['end']
                if result['stocks'][code] is None:
                    excluded += 1
                else:
                    pairs.append((result['stocks'][code], result['index'][market]))
    if not pairs:
        return None
    excess = [stock - index for stock, index in pairs]
    return {'count': len(pairs), 'excluded': excluded,
            'return': round(sum(stock for stock, _ in pairs) / len(pairs), 2),
            'excess': round(sum(excess) / len(pairs), 2),
            'beat_pct': round(sum(value > 0 for value in excess) / len(pairs) * 100)}


def summarize(history: dict[str, dict]) -> dict | None:
    if not history:
        return None
    rows = []
    for kind in KINDS:
        recorded = sum(len(kinds.get(kind, [])) for r in history.values() for kinds in r['signals'].values())
        rows.append({'kind': kind, 'recorded': recorded,
                     **{f'd{horizon}': _summarize_kind(history, kind, horizon) for horizon in HORIZONS}})
    return {'since': min(history), 'days': len(history), 'rows': rows}


def track_signals(data: dict, bars: dict[str, list[dict]], path: Path = HISTORY_PATH) -> dict | None:
    history = load_history(path)
    trade_date = max((v['days'][-1] for v in data['volumes'].values() if v['days']), default=None)
    if trade_date is None:
        return summarize(history)

    # 장중 실행은 수급일과 마감 일봉의 날짜가 달라 한 신호로 묶을 수 없다.
    complete = data['highlights'] is not None and all(rows for groups in data['markets'].values() for rows in groups.values())
    if data['flow_trade_date'] == trade_date and complete:
        history[trade_date] = {'signals': collect_signals(data, trade_date), 'returns': {}}
    else:
        print('[경고] 수급일과 일봉 마감일이 다르거나 빈 자료가 있어 신호를 기록하지 않았습니다.', file=sys.stderr)

    cutoff = date.fromisoformat(trade_date)
    fetch = guarded('성과 일봉', lambda code: fetch_daily_volumes(code, cutoff))

    def get_bars(code: str) -> list[dict] | None:
        if code not in bars:
            rows = fetch(code)
            if rows is None:
                return None
            bars[code] = rows
        return bars[code]

    try:
        fill_returns(history, {market: fetch_index_bars(code, cutoff) for market, code in MARKET_CODES.items()}, get_bars)
    except Exception as exc:
        print(f'[경고] 신호 성과 계산 실패: {exc!r}', file=sys.stderr)
    save_history(history, path)
    return summarize(history)
