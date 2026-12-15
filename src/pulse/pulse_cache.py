"""Per-window pulse cache so 2w↔4w chip switches can reuse finished analyses."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def cache_dir(output_dir: str | Path) -> Path:
    return Path(output_dir) / "pulses"


def cache_path(output_dir: str | Path, weeks: int) -> Path:
    return cache_dir(output_dir) / f"{int(weeks)}w.json"


def save_pulse(output_dir: str | Path, weeks: int, payload: dict[str, Any]) -> Path:
    """Persist a dashboard pulse keyed by window weeks."""

    path = cache_path(output_dir, weeks)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_pulse(
    output_dir: str | Path,
    weeks: int,
    *,
    period_start: str | None = None,
    period_end: str | None = None,
) -> dict[str, Any] | None:
    """Return a cached pulse when weeks (and optional dates) match."""

    path = cache_path(output_dir, weeks)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if int(payload.get("window_weeks") or 0) != int(weeks):
        return None
    if period_start and str(payload.get("period_start") or "")[:10] != str(period_start)[:10]:
        return None
    if period_end and str(payload.get("period_end") or "")[:10] != str(period_end)[:10]:
        return None
    return payload
