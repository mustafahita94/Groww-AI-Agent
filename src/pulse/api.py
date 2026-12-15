"""FastAPI wrapper for Render (or local): expose the pulse pipeline over HTTP."""

from __future__ import annotations

import json
import os
import threading
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from pulse.config import MAX_WINDOW_WEEKS, MIN_WINDOW_WEEKS, PROJECT_ROOT
from pulse.env import load_dotenv
from pulse.pipeline import run_pipeline
from pulse import run_store

load_dotenv(PROJECT_ROOT / ".env")

OUTPUT_DIR = PROJECT_ROOT / "output"
DEFAULT_EXPORT = PROJECT_ROOT / "data" / "raw" / "groww_reviews.csv"
SAMPLE_EXPORT = PROJECT_ROOT / "tests" / "fixtures" / "groww_reviews_sample.csv"


def _default_export_path() -> Path:
    """Prefer the real export; fall back to committed sample for hosted demos."""
    if DEFAULT_EXPORT.exists():
        return DEFAULT_EXPORT
    return SAMPLE_EXPORT


def _cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = [part.strip() for part in raw.split(",") if part.strip()]
    return origins or ["http://localhost:5173"]


def _run_api_key() -> str:
    return (os.environ.get("RUN_API_KEY") or "").strip()


def _default_weeks() -> int:
    try:
        value = int(os.environ.get("WINDOW_WEEKS", "10"))
    except ValueError:
        value = 10
    return max(MIN_WINDOW_WEEKS, min(MAX_WINDOW_WEEKS, value))


def _read_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-KEY")) -> None:
    expected = _run_api_key()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="RUN_API_KEY is not configured on the server",
        )
    if not x_api_key or x_api_key.strip() != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-KEY")


class RunRequest(BaseModel):
    weeks: int | None = Field(default=None, ge=MIN_WINDOW_WEEKS, le=MAX_WINDOW_WEEKS)
    publish_docs: bool = False
    send_email: bool = False
    docs_dry_run: bool = False
    gmail_dry_run: bool = False
    run_date: str | None = None
    export_path: str | None = None


app = FastAPI(
    title="Groww Weekly Review Pulse API",
    version="0.1.0",
    description="Render backend for the Groww weekly review pulse pipeline",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, Any]:
    export_exists = _default_export_path().exists()
    latest = OUTPUT_DIR / "pulse_latest.json"
    return {
        "ok": True,
        "service": "groww-weekly-review-pulse",
        "export_ready": export_exists,
        "has_latest_pulse": latest.exists(),
    }


@app.get("/pulse/latest")
def pulse_latest() -> dict[str, Any]:
    payload = _read_json(OUTPUT_DIR / "pulse_latest.json")
    if isinstance(payload, dict):
        return payload

    # Fallback: assemble from existing local artifacts (pre-API runs).
    summary = _read_json(OUTPUT_DIR / "run_summary.json")
    themes = _read_json(OUTPUT_DIR / "theme_summary.json")
    body_path = OUTPUT_DIR / "weekly_pulse.md"
    body = body_path.read_text(encoding="utf-8") if body_path.exists() else ""

    if not isinstance(summary, dict):
        raise HTTPException(status_code=404, detail="No pulse available yet. Trigger POST /runs.")

    theme_rows = themes if isinstance(themes, list) else []
    top_ids = set(summary.get("top_theme_ids") or [])
    top_themes = [row for row in theme_rows if row.get("theme_id") in top_ids] or theme_rows[:3]
    negative = sum(int(row.get("negative_review_count") or 0) for row in theme_rows)

    return {
        "title": summary.get("pulse_title") or "Groww Weekly Review Pulse",
        "period_start": summary.get("period_start"),
        "period_end": summary.get("period_end"),
        "window_weeks": summary.get("window_weeks"),
        "review_count": summary.get("review_count") or 0,
        "average_rating": None,
        "negative_review_count": negative,
        "themes": theme_rows,
        "top_themes": top_themes,
        "quotes": [],
        "actions": [],
        "body": body,
        "word_count": summary.get("word_count") or 0,
        "delivery_status": summary.get("delivery_status"),
        "doc_id": summary.get("doc_id"),
        "doc_link": summary.get("doc_link"),
        "email_message_id": summary.get("email_message_id"),
    }


@app.get("/themes")
def themes() -> list[dict[str, Any]]:
    payload = _read_json(OUTPUT_DIR / "theme_summary.json")
    if isinstance(payload, list):
        return payload
    latest = _read_json(OUTPUT_DIR / "pulse_latest.json")
    if isinstance(latest, dict) and isinstance(latest.get("themes"), list):
        return latest["themes"]
    raise HTTPException(status_code=404, detail="No theme summary available yet.")


@app.get("/runs")
def list_runs(limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, Any]]:
    return run_store.list_runs(limit=limit)


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    row = run_store.get_run(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return row


def _parse_run_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="run_date must be YYYY-MM-DD") from exc


def _execute_run(run_id: str, request: RunRequest) -> None:
    run_store.update_run(run_id, status="running", stage="pipeline")
    weeks = request.weeks if request.weeks is not None else _default_weeks()
    export = Path(request.export_path) if request.export_path else _default_export_path()
    if not export.is_absolute():
        export = PROJECT_ROOT / export

    try:
        result = run_pipeline(
            export_path=export,
            weeks=weeks,
            run_date=_parse_run_date(request.run_date),
            project_root=PROJECT_ROOT,
            enable_docs=request.publish_docs,
            enable_gmail=request.send_email,
            docs_dry_run=request.docs_dry_run,
            gmail_dry_run=request.gmail_dry_run,
        )
        run_store.update_run(
            run_id,
            status="succeeded" if result.success else "failed",
            success=result.success,
            stage=result.stage,
            reason=result.reason,
            review_count=result.review_count,
            pulse_path=result.pulse_path,
            doc_link=result.doc_link,
            draft_id=result.draft_id,
            delivery_status=result.delivery_status,
        )
    except Exception as exc:  # noqa: BLE001 - surface unexpected failures to the run store
        run_store.update_run(
            run_id,
            status="failed",
            success=False,
            stage="api",
            reason=str(exc),
            delivery_status="failed",
        )


@app.post("/runs", dependencies=[Depends(_require_api_key)])
def start_run(request: RunRequest) -> dict[str, Any]:
    weeks = request.weeks if request.weeks is not None else _default_weeks()
    if weeks < MIN_WINDOW_WEEKS or weeks > MAX_WINDOW_WEEKS:
        raise HTTPException(
            status_code=400,
            detail=f"weeks must be between {MIN_WINDOW_WEEKS} and {MAX_WINDOW_WEEKS}",
        )

    export = Path(request.export_path) if request.export_path else _default_export_path()
    if not export.is_absolute():
        export = PROJECT_ROOT / export
    if not export.exists():
        raise HTTPException(
            status_code=400,
            detail=(
                f"Export not found at {export}. "
                "Place groww_reviews.csv under data/raw/ or ship the sample fixture."
            ),
        )

    row = run_store.create_run(
        weeks=weeks,
        publish_docs=request.publish_docs,
        send_email=request.send_email,
    )
    thread = threading.Thread(
        target=_execute_run,
        args=(row["id"], request.model_copy(update={"weeks": weeks})),
        daemon=True,
    )
    thread.start()
    return {"id": row["id"], "status": row["status"], "weeks": weeks}
