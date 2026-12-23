from __future__ import annotations

import asyncio
import csv
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from fishwatch.core import FishWatchStore, ReplayEngine, export_csv, percentile_nearest_rank
from fishwatch.dingtalk import DingTalkClient


def data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "FishWatch"
    return Path.home() / ".fishwatch"


ROOT = Path(__file__).resolve().parent.parent
STORE = FishWatchStore(data_dir() / "fishwatch.sqlite3")
RULES_PATH = ROOT / "handoff" / "acceptance" / "rules.json"
EVENTS_PATH = ROOT / "handoff" / "acceptance" / "events.jsonl"
EXPORT_DIR = data_dir() / "exports"
CONFIG_PATH = data_dir() / "ding_config.json"
RUNTIME_PAUSED = False


def load_rules() -> dict:
    if RULES_PATH.exists():
        return json.loads(RULES_PATH.read_text(encoding="utf-8"))
    return {"schema": 1, "dataset": "demo-v1", "channel": "mock", "group_id": "local-test",
            "blocked_sellers": [], "rules": []}


def load_ding_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


app = FastAPI(title="FishWatch", docs_url=None, redoc_url=None)
static_dir = ROOT / "fishwatch" / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = (request.headers.get("host") or "").split(":")[0].lower()
    origin = request.headers.get("origin")
    if host not in ("127.0.0.1", "localhost", "::1"):
        return JSONResponse(status_code=403, content={"detail": "仅允许本机访问"})
    if origin:
        origin_host = origin.lower().replace("http://", "").replace("https://", "").split("/")[0].split(":")[0]
        if origin_host not in ("127.0.0.1", "localhost", "::1"):
            return JSONResponse(status_code=403, content={"detail": "仅允许本机来源"})
    return await call_next(request)


@app.get("/")
async def index():
    return FileResponse(static_dir / "index.html")


@app.get("/api/status")
async def status():
    events = STORE.list_events()
    queued = sum(1 for r in events if r["decision"] == "queued")
    accepted = sum(1 for r in events if r["send_state"] == "mock_accepted")
    return {
        "mode": "demo" if queued or events else "idle",
        "paused": RUNTIME_PAUSED,
        "source": "demo-v1",
        "source_scope": "本地回放模拟数据，不是闲鱼真实货源",
        "real_source": "未验证",
        "ding": "未验证",
        "events": len(events),
        "queued": queued,
        "accepted": accepted,
        "data_dir": str(data_dir()),
    }


@app.post("/api/demo/start")
async def demo_start():
    STORE.clear_events()
    engine = ReplayEngine(STORE, load_rules())
    for line in EVENTS_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            engine.process_event(json.loads(line))
            await asyncio.sleep(0.01)
    path = export_csv(STORE, EXPORT_DIR / "demo.csv")
    events = STORE.list_events()
    local_ms = [float(r["local_ms"]) for r in events if r["local_ms"] is not None]
    return {
        "ok": True,
        "export": str(path),
        "count": len(events),
        "cards": sum(1 for r in events if r["send_count"] == 1),
        "duplicates": sum(1 for r in events if r["decision"] == "duplicate"),
        "p95_local_ms": percentile_nearest_rank(local_ms, 0.95),
    }


@app.get("/api/events")
async def events():
    result = []
    for row in STORE.list_events():
        result.append({
            "seq": row["seq"],
            "trace_id": row["trace_id"],
            "item_id": row["item_id"] or "",
            "decision": row["decision"],
            "rule_ids": row["rule_ids"].split("|") if row["rule_ids"] else [],
            "channel": row["channel"],
            "send_state": row["send_state"],
            "send_count": row["send_count"],
            "local_ms": row["local_ms"],
            "raw": json.loads(row["raw_json"]),
        })
    return result


@app.get("/api/rules")
async def get_rules():
    return load_rules()


class RulesUpdate(BaseModel):
    rules: list[dict]
    blocked_sellers: list[str] = []


@app.put("/api/rules")
async def update_rules(payload: RulesUpdate):
    cfg = load_rules()
    cfg["rules"] = payload.rules
    cfg["blocked_sellers"] = payload.blocked_sellers
    return cfg


@app.post("/api/pause")
async def pause():
    global RUNTIME_PAUSED
    RUNTIME_PAUSED = True
    return {"paused": True}


@app.post("/api/resume")
async def resume():
    global RUNTIME_PAUSED
    RUNTIME_PAUSED = False
    return {"paused": False}


@app.get("/api/export/demo.csv")
async def download_demo():
    path = EXPORT_DIR / "demo.csv"
    if not path.exists():
        export_csv(STORE, path)
    return FileResponse(path, filename="demo.csv", media_type="text/csv")


class DingConfig(BaseModel):
    kind: str = "webhook"
    webhook_url: str = ""
    secret: str = ""
    app_key: str = ""
    app_secret: str = ""
    robot_code: str = ""
    open_conversation_id: str = ""


@app.get("/api/ding/config")
async def ding_config():
    cfg = load_ding_config()
    for key in ("webhook_url", "secret", "app_key", "app_secret", "robot_code"):
        if cfg.get(key):
            cfg[key + "_set"] = True
            cfg[key] = ""
    return cfg


@app.put("/api/ding/config")
async def update_ding_config(payload: DingConfig):
    cfg = payload.model_dump(exclude_none=True)
    existing = load_ding_config()
    secret_fields = ("webhook_url", "secret", "app_key", "app_secret")
    for field in secret_fields:
        if not cfg[field]:
            cfg[field] = existing.get(field, "")
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "sensitive_fields_saved": True}


@app.post("/api/ding/test")
async def ding_test(request: Request):
    cfg = load_ding_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="钉钉配置为空")
    client = DingTalkClient(cfg.get("kind", "webhook"), cfg)
    result = await client.send_test("TEST-" + datetime.now(timezone.utc).strftime("%H%M%S"))
    return {
        "success": result.success,
        "state": result.state,
        "message": result.message,
        "process_key": result.process_key,
    }
