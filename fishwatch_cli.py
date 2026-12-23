import argparse
import json
from pathlib import Path

from fishwatch.core import FishWatchStore, ReplayEngine, export_csv


def replay(events_path: Path, rules_path: Path, output_csv: Path, db_path: Path) -> None:
    store = FishWatchStore(db_path)
    store.clear_events()
    engine = ReplayEngine(store, json.loads(rules_path.read_text(encoding="utf-8")))
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            engine.process_event(json.loads(line))
    export_csv(store, output_csv)


def main() -> None:
    parser = argparse.ArgumentParser(description="FishWatch local replay")
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--rules", type=Path, required=True)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=Path("data/fishwatch.sqlite3"))
    args = parser.parse_args()
    replay(args.events, args.rules, args.csv, args.db)


if __name__ == "__main__":
    main()
