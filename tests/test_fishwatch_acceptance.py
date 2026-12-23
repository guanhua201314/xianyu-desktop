import csv
import json
import math
import tempfile
from pathlib import Path

from fishwatch.core import FishWatchStore, ReplayEngine, export_csv, percentile_nearest_rank


BASE = Path(__file__).resolve().parent.parent / "handoff" / "acceptance"


def test_offline_acceptance_contract():
    rules = json.loads((BASE / "rules.json").read_text(encoding="utf-8"))
    events = [
        json.loads(line)
        for line in (BASE / "events.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    expected = [
        json.loads(line)
        for line in (BASE / "expected.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    with tempfile.TemporaryDirectory() as td:
        store = FishWatchStore(Path(td) / "fishwatch.sqlite3")
        engine = ReplayEngine(store, rules)
        got = [engine.process_event(event) for event in events]
        actual = [
            {
                "seq": r["seq"],
                "item_id": r["item_id"],
                "decision": r["decision"],
                "rule_ids": r["rule_ids"],
            }
            for r in got
        ]
        for want, row in zip(expected, actual):
            assert row["seq"] == want["seq"]
            assert row["item_id"] == want["item_id"]
            assert row["decision"] == want["decision"]
            assert row["rule_ids"] == want["rule_ids"]

        output = export_csv(store, Path(td) / "demo.csv")
        with output.open(encoding="utf-8-sig", newline="") as f:
            records = list(csv.DictReader(f))
        assert len(records) == 15
        assert sum(r["send_count"] == "1" for r in records) == 4
        for r in records:
            if r["decision"] == "queued":
                assert r["send_state"] == "mock_accepted"
                assert float(r["local_ms"]) >= 0
                assert math.isfinite(float(r["local_ms"]))
            else:
                assert r["send_state"] == "none"
                assert r["send_count"] == "0"
                assert r["local_ms"] == ""


def test_load_1000_and_percentile():
    rules = json.loads((BASE / "rules.json").read_text(encoding="utf-8"))
    seed = json.loads((BASE / "events.jsonl").read_text(encoding="utf-8").splitlines()[0])
    with tempfile.TemporaryDirectory() as td:
        store = FishWatchStore(Path(td) / "load.sqlite3")
        engine = ReplayEngine(store, rules)
        got = []
        for i in range(1000):
            event = dict(seed)
            event.update(seq=i + 1, offset_ms=i * 50, item_id=f"LOAD{i % 500:04d}",
                         published_at=None)
            got.append(engine.process_event(event))
        assert sum(r["decision"] == "queued" for r in got) == 500
        assert sum(r["decision"] == "duplicate" for r in got) == 500
        local = [r["local_ms"] for r in got if r["local_ms"] is not None]
        p95 = percentile_nearest_rank(local, 0.95)
        assert p95 is not None
