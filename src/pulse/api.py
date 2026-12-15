"""FastAPI wrapper for Render (or local): expose the pulse pipeline over HTTP."""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from pulse.config import MAX_WINDOW_WEEKS, MIN_WINDOW_WEEKS, PROJECT_ROOT, load_config
from pulse.window import weeks_from_period
from pulse.env import load_dotenv
from pulse.mcp.docs import create_mcp_client_from_settings
from pulse.mcp.gmail import GmailDeliveryError, send_pulse_email
from pulse.models import ActionIdea, PulsePayload, Quote, ThemeSummary
from pulse.pipeline import run_pipeline
from pulse import run_store

load_dotenv(PROJECT_ROOT / ".env")

logger = logging.getLogger(__name__)

OUTPUT_DIR = PROJECT_ROOT / "output"
DEFAULT_EXPORT = PROJECT_ROOT / "data" / "raw" / "groww_reviews.csv"
DEMO_EXPORT = PROJECT_ROOT / "data" / "fixtures" / "groww_reviews_demo.csv"
SAMPLE_EXPORT = PROJECT_ROOT / "tests" / "fixtures" / "groww_reviews_sample.csv"
DEMO_PULSE_FIXTURE = PROJECT_ROOT / "data" / "fixtures" / "pulse_latest.json"


def _default_export_path() -> Path:
    """Prefer the real export; then the committed demo CSV; then the tiny sample."""
    if DEFAULT_EXPORT.exists():
        return DEFAULT_EXPORT
    if DEMO_EXPORT.exists():
        return DEMO_EXPORT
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
    period_start: str | None = None
    period_end: str | None = None
    publish_docs: bool = False
    send_email: bool = False
    docs_dry_run: bool = False
    gmail_dry_run: bool = False
    run_date: str | None = None
    export_path: str | None = None


class EmailDeliverRequest(BaseModel):
    dry_run: bool = False
    recipient: str | None = None


def _theme_from_row(row: dict[str, Any]) -> ThemeSummary:
    return ThemeSummary(
        theme_id=str(row.get("theme_id") or ""),
        name=str(row.get("name") or ""),
        mention_count=int(row.get("mention_count") or 0),
        share=float(row.get("share") or 0.0),
        average_rating=float(row.get("average_rating") or 0.0),
        negative_review_count=int(row.get("negative_review_count") or 0),
        rank=int(row.get("rank") or 0),
        recent_week_count=int(row.get("recent_week_count") or 0),
        score=float(row.get("score") or 0.0),
    )


def _pulse_from_latest(payload: dict[str, Any]) -> PulsePayload:
    body = str(payload.get("body") or "").strip()
    if not body:
        body_path = OUTPUT_DIR / "weekly_pulse.md"
        if body_path.exists():
            body = body_path.read_text(encoding="utf-8").strip()
    if not body:
        raise HTTPException(status_code=404, detail="No pulse body available to email")

    top_rows = payload.get("top_themes") or payload.get("themes") or []
    quote_rows = payload.get("quotes") or []
    action_rows = payload.get("actions") or []

    return PulsePayload(
        title=str(payload.get("title") or "Groww Weekly Review Pulse"),
        period_start=payload.get("period_start") or "",
        period_end=payload.get("period_end") or "",
        review_count=int(payload.get("review_count") or 0),
        average_rating=float(payload.get("average_rating") or 0.0),
        top_themes=[_theme_from_row(row) for row in top_rows if isinstance(row, dict)],
        quotes=[
            Quote(
                text=str(row.get("text") or ""),
                rating=row.get("rating"),
                theme_id=str(row.get("theme_id") or ""),
                run_id=str(row.get("run_id") or ""),
                source_field=str(row.get("source_field") or "text"),
            )
            for row in quote_rows
            if isinstance(row, dict)
        ],
        actions=[
            ActionIdea(
                theme_id=str(row.get("theme_id") or ""),
                theme_name=str(row.get("theme_name") or ""),
                text=str(row.get("text") or ""),
            )
            for row in action_rows
            if isinstance(row, dict)
        ],
        body=body,
        word_count=int(payload.get("word_count") or len(body.split())),
    )


def _seed_demo_pulse_if_missing() -> bool:
    """Copy committed demo pulse into output/ so dashboard loads without a full run."""
    target = OUTPUT_DIR / "pulse_latest.json"
    if target.exists():
        return False
    if not DEMO_PULSE_FIXTURE.exists():
        return False
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DEMO_PULSE_FIXTURE, target)
    logger.info("Seeded demo pulse fixture to %s", target)
    return True


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    _seed_demo_pulse_if_missing()
    yield


app = FastAPI(
    title="Groww Weekly Review Pulse API",
    version="0.1.0",
    description="Render backend for the Groww weekly review pulse pipeline",
    lifespan=_lifespan,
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
    if not latest.exists():
        _seed_demo_pulse_if_missing()
    payload = _read_json(latest) if latest.exists() else None
    return {
        "ok": True,
        "service": "groww-weekly-review-pulse",
        "export_ready": export_exists,
        "has_latest_pulse": latest.exists(),
        "demo_fixture": bool(isinstance(payload, dict) and payload.get("is_demo_fixture")),
    }


@app.get("/pulse/latest")
def pulse_latest() -> dict[str, Any]:
    payload = _read_json(OUTPUT_DIR / "pulse_latest.json")
    if isinstance(payload, dict):
        return payload

    if _seed_demo_pulse_if_missing():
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


def _parse_iso_date(value: str | None, field: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{field} must be YYYY-MM-DD") from exc


def _parse_run_date(value: str | None) -> date | None:
    return _parse_iso_date(value, "run_date")


def _execute_run(run_id: str, request: RunRequest) -> None:
    run_store.update_run(run_id, status="running", stage="pipeline")
    custom = bool(request.period_start and request.period_end)
    weeks = None if custom else (request.weeks if request.weeks is not None else _default_weeks())
    export = Path(request.export_path) if request.export_path else _default_export_path()
    if not export.is_absolute():
        export = PROJECT_ROOT / export

    try:
        result = run_pipeline(
            export_path=export,
            weeks=weeks,
            run_date=_parse_run_date(request.run_date),
            period_start=_parse_iso_date(request.period_start, "period_start"),
            period_end=_parse_iso_date(request.period_end, "period_end"),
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
    has_start = bool(request.period_start)
    has_end = bool(request.period_end)
    if has_start != has_end:
        raise HTTPException(
            status_code=400,
            detail="Provide both period_start and period_end for a custom range",
        )

    custom = has_start and has_end
    period_start = _parse_iso_date(request.period_start, "period_start")
    period_end = _parse_iso_date(request.period_end, "period_end")
    if custom and period_start is not None and period_end is not None:
        if period_start > period_end:
            raise HTTPException(
                status_code=400,
                detail="period_start must be on or before period_end",
            )
        weeks = weeks_from_period(period_start, period_end)
    else:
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
        period_start=request.period_start,
        period_end=request.period_end,
    )
    payload = request.model_copy(
        update={"weeks": None if custom else weeks},
    )
    thread = threading.Thread(
        target=_execute_run,
        args=(row["id"], payload),
        daemon=True,
    )
    thread.start()
    return {
        "id": row["id"],
        "status": row["status"],
        "weeks": weeks,
        "period_start": request.period_start,
        "period_end": request.period_end,
    }


@app.post("/deliver/email", dependencies=[Depends(_require_api_key)])
def deliver_email(request: EmailDeliverRequest) -> dict[str, Any]:
    """Send the current pulse by email without re-running the full pipeline."""

    payload = _read_json(OUTPUT_DIR / "pulse_latest.json")
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=404,
            detail="No pulse available yet. Run the weekly pulse first.",
        )

    pulse = _pulse_from_latest(payload)
    try:
        config = load_config(project_root=PROJECT_ROOT)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Failed to load settings: {exc}") from exc

    recipient = (request.recipient or "").strip() or config.settings.draft_recipient
    doc_link = (payload.get("doc_link") or "").strip() or None

    try:
        mcp = create_mcp_client_from_settings(
            server_url=config.settings.mcp_server_url,
            api_key=config.settings.mcp_api_key,
        )
        emailed = send_pulse_email(
            pulse,
            recipient=recipient,
            title_prefix=config.settings.doc_title_prefix,
            client=mcp,
            doc_link=doc_link,
            require_doc_link=False,
            dry_run=request.dry_run,
        )
    except GmailDeliveryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Email delivery failed: {exc}") from exc

    # Persist message id onto the latest pulse artifact for the UI.
    payload["email_message_id"] = emailed.message_id
    payload["delivery_status"] = "email_sent_dry_run" if emailed.dry_run else "email_sent"
    try:
        (OUTPUT_DIR / "pulse_latest.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass

    return {
        "ok": True,
        "message_id": emailed.message_id,
        "recipient": emailed.recipient,
        "dry_run": emailed.dry_run,
        "summary": emailed.summary,
        "delivery_status": payload["delivery_status"],
    }
