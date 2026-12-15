"""Lightweight JSON store for API run history and in-flight status."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pulse.config import PROJECT_ROOT

_LOCK = threading.Lock()


def _default_path() -> Path:
    return PROJECT_ROOT / "output" / "run_history.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return payload if isinstance(payload, list) else []


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


def create_run(
    *,
    weeks: int,
    publish_docs: bool,
    send_email: bool,
    period_start: str | None = None,
    period_end: str | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    store = path or _default_path()
    row = {
        "id": str(uuid.uuid4()),
        "status": "queued",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "weeks": weeks,
        "period_start": period_start,
        "period_end": period_end,
        "publish_docs": publish_docs,
        "send_email": send_email,
        "success": None,
        "stage": None,
        "reason": "",
        "review_count": 0,
        "pulse_path": None,
        "doc_link": None,
        "draft_id": None,
        "delivery_status": "not_started",
    }
    with _LOCK:
        rows = _read(store)
        rows.insert(0, row)
        _write(store, rows[:100])
    return dict(row)


def update_run(run_id: str, path: Path | None = None, **fields: Any) -> dict[str, Any] | None:
    store = path or _default_path()
    with _LOCK:
        rows = _read(store)
        for index, row in enumerate(rows):
            if row.get("id") != run_id:
                continue
            updated = dict(row)
            updated.update(fields)
            updated["updated_at"] = _now_iso()
            rows[index] = updated
            _write(store, rows)
            return dict(updated)
    return None


def get_run(run_id: str, path: Path | None = None) -> dict[str, Any] | None:
    store = path or _default_path()
    with _LOCK:
        for row in _read(store):
            if row.get("id") == run_id:
                return dict(row)
    return None


def list_runs(limit: int = 20, path: Path | None = None) -> list[dict[str, Any]]:
    store = path or _default_path()
    with _LOCK:
        rows = _read(store)
    return [dict(row) for row in rows[: max(1, min(limit, 100))]]
