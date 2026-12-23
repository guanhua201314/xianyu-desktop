"""Verify exports from the offline desktop demo. No network or third-party packages."""
import csv, json, math, sys
from pathlib import Path
base = Path(__file__).resolve().parent

def check(path):
    expected = [json.loads(s) for s in (base/'expected.jsonl').read_text(encoding='utf-8').splitlines()]
    with open(path, encoding='utf-8-sig', newline='') as stream:
        records = list(csv.DictReader(stream))
    if len(records) != len(expected):
        raise ValueError(f'expected {len(expected)} events, got {len(records)}')
    records.sort(key=lambda r:int(r['seq']))
    ms = []
    for want, got in zip(expected, records):
        seq = want['seq']
        hit = want['decision'] == 'queued'
        fields = {'seq':str(seq),'item_id':want['item_id'],'decision':want['decision'],
                  'rule_ids':'|'.join(want['rule_ids']),'channel':'mock',
                  'send_state':'mock_accepted' if hit else 'none','send_count':'1' if hit else '0'}
        for key, value in fields.items():
            if got[key] != value:
                raise ValueError(f"seq={seq} {key}: expected {value!r}, got {got[key]!r}")
        if hit:
            elapsed = float(got['local_ms'])
            if not math.isfinite(elapsed) or elapsed < 0:
                raise ValueError(f'seq={seq} invalid local_ms')
            ms.append(elapsed)
        elif got['local_ms'] != '':
            raise ValueError(f'seq={seq} local_ms should be blank')
    print(f'PASS: {len(records)} events, {len(ms)} mock sends. Local times (ms): {ms}')
    print('Functional test only. No real listing or DingTalk delivery verified.')
if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: python check_export.py path/to/demo.csv')
    try:
        check(sys.argv[1])
    except (ValueError, KeyError, OSError, csv.Error) as exc:
        sys.exit(f'FAIL: {exc}')
