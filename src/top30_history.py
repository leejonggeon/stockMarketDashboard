"""거래일별 Top 30 종목코드만 한 줄씩 저장하고, 직전 기록과 비교해 신규 진입을 표시합니다."""
import json
import sys
from pathlib import Path

HISTORY_PATH = Path(__file__).resolve().parent.parent / 'data' / 'top30_history.jsonl'


def load_history(path: Path = HISTORY_PATH) -> dict[str, dict]:
    if not path.exists():
        return {}
    records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]
    return {record['date']: record['lists'] for record in records}


def mark_new_entries(markets: dict, history: dict[str, dict], trade_date: str | None) -> str | None:
    """직전 기록에 없던 종목에 is_new를 표시하고 비교한 거래일을 반환한다."""
    previous = max((day for day in history if trade_date and day < trade_date), default=None)
    if previous is None:
        return None
    for market, groups in markets.items():
        for group, rows in groups.items():
            known = set(history[previous][market][group])
            for row in rows:
                row['is_new'] = row['code'] not in known
    return previous


def record_lists(markets: dict, trade_date: str | None, path: Path = HISTORY_PATH) -> None:
    """같은 거래일을 다시 실행하면 그 줄을 교체한다."""
    lists = {market: {group: [row['code'] for row in rows] for group, rows in groups.items()}
             for market, groups in markets.items()}
    # 빈 목록을 저장하면 다음 거래일에 모든 종목이 신규로 표시된다.
    if not trade_date or not all(codes for groups in lists.values() for codes in groups.values()):
        print('[경고] 거래일을 모르거나 빈 목록이 있어 Top 30 이력을 저장하지 않았습니다.', file=sys.stderr)
        return
    history = {**load_history(path), trade_date: lists}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        ''.join(json.dumps({'date': day, 'lists': history[day]}, separators=(',', ':')) + '\n' for day in sorted(history)),
        encoding='utf-8', newline='\n',
    )
