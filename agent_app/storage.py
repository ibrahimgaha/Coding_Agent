from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any


@contextmanager
def connect():
    path = Path(os.getenv("DATABASE_PATH", "agent_history.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS tasks (task_id TEXT PRIMARY KEY, started_at TEXT, ended_at TEXT, status TEXT, verdict TEXT, model TEXT, payload TEXT, cost_usd REAL, duration REAL)")
        db.commit()
        yield db
        db.commit()
    finally:
        db.close()


def save_task(task: dict[str, Any]) -> None:
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?,?,?,?,?)", (
            task["task_id"], task.get("started_at"), task.get("ended_at"), task.get("status"),
            task.get("verdict"), task.get("model"), json.dumps(task, ensure_ascii=False),
            task.get("cost_usd", 0), task.get("total_duration", 0)))


def load_tasks() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM tasks ORDER BY started_at DESC").fetchall()
    return [json.loads(row[0]) for row in rows]
