from __future__ import annotations

import csv
import json
import sqlite3
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Iterable


def normalize(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKC", value)
    return " ".join(value.casefold().split())


class FishWatchStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA busy_timeout=30000")
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _initialize(self) -> None:
        with self._lock, self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL);
                INSERT INTO schema_version(version)
                SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM schema_version);

                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    source_namespace TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    rules_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS items (
                    namespace TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    PRIMARY KEY(namespace, item_id)
                );

                CREATE TABLE IF NOT EXISTS sent (
                    namespace TEXT NOT NULL,
                    source TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    notice_type TEXT NOT NULL DEFAULT 'first_seen',
                    rule_ids TEXT NOT NULL,
                    trace_id TEXT NOT NULL,
                    sent_at TEXT,
                    send_state TEXT NOT NULL,
                    PRIMARY KEY(namespace, source, item_id, channel, group_id, notice_type)
                );

                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY,
                    trace_id TEXT NOT NULL,
                    source TEXT,
                    item_id TEXT,
                    decision TEXT NOT NULL,
                    rule_ids TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    send_state TEXT NOT NULL,
                    send_count INTEGER NOT NULL,
                    local_ms REAL,
                    raw_json TEXT NOT NULL,
                    received_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS seller_blocks (
                    namespace TEXT NOT NULL,
                    seller_id TEXT NOT NULL,
                    reason TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(namespace, seller_id)
                );

                CREATE TABLE IF NOT EXISTS outbox (
                    trace_id TEXT PRIMARY KEY,
                    namespace TEXT NOT NULL,
                    source TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_attempt TEXT,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS timings (
                    trace_id TEXT PRIMARY KEY,
                    published_at TEXT,
                    received_at TEXT,
                    queued_at TEXT,
                    request_at TEXT,
                    accepted_at TEXT,
                    mobile_at TEXT,
                    local_ms REAL,
                    queue_ms REAL,
                    interface_ms REAL
                );
                """
            )

    def add_block(self, namespace: str, seller_id: str, reason: str = "") -> None:
        with self._lock, self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO seller_blocks(namespace,seller_id,reason,created_at) VALUES(?,?,?,?)",
                (namespace, seller_id, reason, iso_now()),
            )

    def remove_block(self, namespace: str, seller_id: str) -> None:
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM seller_blocks WHERE namespace=? AND seller_id=?", (namespace, seller_id))

    def is_blocked(self, namespace: str, seller_id: str | None) -> bool:
        if not seller_id:
            return False
        with self._lock, self._connect() as con:
            row = con.execute(
                "SELECT 1 FROM seller_blocks WHERE namespace=? AND seller_id=?",
                (namespace, seller_id),
            ).fetchone()
            return row is not None

    def save_event(self, record: dict) -> None:
        with self._lock, self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO events(
                    seq,trace_id,source,item_id,decision,rule_ids,channel,
                    send_state,send_count,local_ms,raw_json,received_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    record["seq"], record["trace_id"], record.get("source"), record.get("item_id"),
                    record["decision"], "|".join(record["rule_ids"]), record["channel"],
                    record["send_state"], record["send_count"], record.get("local_ms"),
                    json.dumps(record["raw"], ensure_ascii=False),
                    record["received_at"],
                ),
            )

    def list_events(self) -> list[dict]:
        with self._lock, self._connect() as con:
            rows = con.execute("SELECT * FROM events ORDER BY seq").fetchall()
        return [dict(row) for row in rows]

    def clear_events(self) -> None:
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM events")
            con.execute("DELETE FROM sent")
            con.execute("DELETE FROM items")
            con.execute("DELETE FROM outbox")
            con.execute("DELETE FROM timings")


def iso_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class RuleEngine:
    def __init__(self, rules_doc: dict):
        self.namespace = rules_doc.get("dataset", "demo-v1")
        self.channel = rules_doc.get("channel", "mock")
        self.group_id = rules_doc.get("group_id", "local-test")
        self.blocked_sellers = set(rules_doc.get("blocked_sellers", []))
        self.rules = rules_doc.get("rules", [])

    def evaluate(self, event: dict, store: FishWatchStore) -> tuple[str, list[str]]:
        item_id = str(event.get("item_id") or "").strip()
        if not item_id:
            return "invalid", []
        if str(event.get("status") or "active").casefold() != "active":
            return "inactive", []
        seller_id = event.get("seller_id")
        if seller_id and str(seller_id) in self.blocked_sellers:
            return "blocked", []
        if store.is_blocked(self.namespace, str(seller_id) if seller_id else ""):
            return "blocked", []

        price = event.get("price_fen")
        title = normalize(event.get("title"))
        region = str(event.get("region") or "")

        if any(
            normalize(excluded) in title
            for rule in self.rules
            for excluded in rule.get("exclude", [])
        ):
            return "excluded", []

        matched: list[str] = []
        for rule in self.rules:
            any_terms = [normalize(x) for x in rule.get("any", [])]
            exclude_terms = [normalize(x) for x in rule.get("exclude", [])]
            if exclude_terms and any(x in title for x in exclude_terms):
                continue
            if not any_terms or not any(x in title for x in any_terms):
                continue
            regions = rule.get("region") or []
            if regions and region not in regions:
                continue
            if price is None:
                continue
            if not isinstance(price, int):
                continue
            if price < rule["min_fen"] or price > rule["max_fen"]:
                continue
            matched.append(rule["id"])

        if price is None:
            return "price_unknown", []
        if not matched:
            region_ok = any(region in (r.get("region") or []) for r in self.rules)
            if region and not region_ok:
                return "region_out", []
            if any(
                normalize(t) in title
                for r in self.rules
                for t in r.get("any", [])
            ):
                return "price_out", []
            return "no_match", []
        return "queued", sorted(set(matched))


class ReplayEngine:
    def __init__(self, store: FishWatchStore, rules_doc: dict):
        self.store = store
        self.rules = RuleEngine(rules_doc)

    def process_event(self, event: dict) -> dict:
        trace_id = str(uuid.uuid4())
        received_ns = time.perf_counter_ns()
        source = str(event.get("source") or "unknown")
        item_id = str(event.get("item_id") or "").strip()
        namespace = self.rules.namespace
        sent_key = (namespace, source, item_id, self.rules.channel, self.rules.group_id, "first_seen")

        decision = "invalid"
        rule_ids: list[str] = []
        send_state = "none"
        send_count = 0
        local_ms: float | None = None

        if item_id:
            decision, rule_ids = self.rules.evaluate(event, self.store)
            if decision == "queued":
                with self.store._lock, self.store._connect() as con:
                    con.execute(
                        "INSERT OR IGNORE INTO items(namespace,item_id,snapshot_json,first_seen) VALUES(?,?,?,?)",
                        (namespace, item_id, json.dumps(event, ensure_ascii=False), iso_now()),
                    )
                    prior = con.execute(
                        "SELECT 1 FROM sent WHERE namespace=? AND source=? AND item_id=? AND channel=? AND group_id=? AND notice_type=?",
                        sent_key,
                    ).fetchone()
                    if prior:
                        decision = "duplicate"
                        rule_ids = []
                    else:
                        elapsed_ns = time.perf_counter_ns() - received_ns
                        local_ms = round(elapsed_ns / 1_000_000, 3)
                        con.execute(
                            """
                            INSERT INTO sent(namespace,source,item_id,channel,group_id,notice_type,rule_ids,trace_id,sent_at,send_state)
                            VALUES(?,?,?,?,?,?,?,?,?,?)
                            """,
                            (namespace, source, item_id, self.rules.channel,
                             self.rules.group_id, "first_seen", "|".join(rule_ids),
                             trace_id, iso_now(), "mock_accepted"),
                        )
                        con.execute(
                            "INSERT INTO outbox(trace_id,namespace,source,item_id,channel,group_id,status,payload_json,attempts,next_attempt,last_error,created_at,updated_at) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (trace_id, namespace, source, item_id, self.rules.channel,
                             self.rules.group_id, "accepted",
                             json.dumps(event, ensure_ascii=False), 1, None, None,
                             iso_now(), iso_now()),
                        )
                        send_state = "mock_accepted"
                        send_count = 1

        record = {
            "seq": int(event.get("seq")),
            "trace_id": trace_id,
            "source": source,
            "item_id": item_id,
            "decision": decision,
            "rule_ids": rule_ids,
            "channel": self.rules.channel,
            "send_state": send_state,
            "send_count": send_count,
            "local_ms": local_ms,
            "raw": event,
            "received_at": iso_now(),
        }
        self.store.save_event(record)
        return record


def export_csv(store: FishWatchStore, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["seq", "item_id", "decision", "rule_ids", "channel", "send_state", "send_count", "local_ms"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in store.list_events():
            writer.writerow({
                "seq": row["seq"],
                "item_id": row["item_id"] or "",
                "decision": row["decision"],
                "rule_ids": row["rule_ids"],
                "channel": row["channel"],
                "send_state": row["send_state"],
                "send_count": row["send_count"],
                "local_ms": "" if row["local_ms"] is None else str(row["local_ms"]),
            })
    return path


def percentile_nearest_rank(values: Iterable[float], p: float) -> float | None:
    ordered = sorted(v for v in values if v is not None)
    if not ordered:
        return None
    import math
    rank = math.ceil(p * len(ordered))
    return ordered[max(0, rank - 1)]
