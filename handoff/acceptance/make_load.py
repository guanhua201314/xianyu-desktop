"""Print deterministic synthetic events to a UTF-8 JSONL file for local replay only."""
from pathlib import Path
import sys,json
base=Path(__file__).resolve().parent
if len(sys.argv)!=2:
    sys.exit('Usage: python make_load.py NEW_OUTPUT.jsonl')
seed=json.loads((base/'events.jsonl').read_text(encoding='utf-8').splitlines()[0])
with open(sys.argv[1],'x',encoding='utf-8') as f:
    for i in range(1000):
        row=dict(seed,seq=i+1,offset_ms=i*50,item_id=f'LOAD{i%500:04d}',published_at=None)
        f.write(json.dumps(row,ensure_ascii=False)+'\n')
print('1000 demo events at 20/s. Expect 500 queued and 500 duplicate in an empty demo namespace.')
