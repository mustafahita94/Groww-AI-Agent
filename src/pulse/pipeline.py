"""Orchestrate the weekly review pulse stages and stop at the first failure."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Protocol

from pulse.artifacts import update_run_summary_delivery, write_artifacts
from pulse.cluster import ClusterError, assign_themes
from pulse.compose import ComposeError, compose_pulse, compose_pulse_local
from pulse.config import (
    MAX_WINDOW_WEEKS,
    MIN_WINDOW_WEEKS,
    PROJECT_ROOT,
    AppConfig,
    ConfigError,
    load_config,
)
from pulse.ingest import IngestError, load_reviews
from pulse.llm.groq import INSIGHTS_MAX_TOKENS, GroqClient, GroqError
from pulse.mcp.client import McpError, SupportsMcp
from pulse.mcp.docs import (
    DocsDeliveryError,
    create_mcp_client_from_settings,
    publish_pulse_to_docs,
)
from pulse.mcp.gmail import GmailDeliveryError, send_pulse_email
from pulse.models import RunResult
from pulse.quotes import QuoteError, select_quotes
from pulse.rank import RankError, rank_themes
from pulse.sanitize import SanitizeError, sanitize_reviews
from pulse.validate import ValidationResult, validate_local, validate_pulse
from pulse.window import (
    WindowError,
    WindowResult,
    filter_window,
    prefilter_raw_reviews,
    resolve_period,
)


class SupportsChat(Protocol):
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = INSIGHTS_MAX_TOKENS,
    ) -> str: ...


def _fail(stage: str, reason: str, **extra: object) -> RunResult:
    payload = {
        "success": False,
        "stage": stage,
        "reason": reason,
        "pulse_path": None,
        "validation_passed": False,
        "delivery_status": "blocked",
    }
    payload.update(extra)
    return RunResult(**payload)  # type: ignore[arg-type]


def run_pipeline(
    *,
    export_path: str | Path | None = None,
    weeks: int | None = None,
    run_date: date | None = None,
    period_start: date | None = None,
    period_end: date | None = None,
    project_root: str | Path | None = None,
    processed_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
    client: SupportsChat | None = None,
    mcp_client: SupportsMcp | None = None,
    enable_docs: bool = False,
    enable_gmail: bool = False,
    docs_dry_run: bool = False,
    gmail_dry_run: bool = False,
    settings_path: str | Path | None = None,
    themes_path: str | Path | None = None,
    skip_llm: bool = False,
) -> RunResult:
    """Run raw export → clean → theme → LLM report → validate → local artifacts.

    Docs delivery runs only when ``enable_docs`` is true, after validation.
    Gmail delivery runs only when ``enable_gmail`` is true, after validation
    (and after Docs when both are enabled so the Doc link can be included).

    When ``skip_llm`` is true (UI week-chip switches), compose uses local
    metric-backed copy and Groq validation is skipped so 2w→4w finishes in
    a few seconds instead of waiting on Groq.
    """

    root = Path(project_root) if project_root else PROJECT_ROOT
    processed_root = Path(processed_dir) if processed_dir else root / "data" / "processed"
    output_root = Path(output_dir) if output_dir else root / "output"

    # --- load configuration ---
    try:
        config: AppConfig = load_config(
            settings_path=settings_path,
            themes_path=themes_path,
            project_root=root,
        )
    except ConfigError as exc:
        return _fail("config", str(exc))

    try:
        resolved_start, resolved_end, window_weeks, custom_period = resolve_period(
            window_weeks=config.settings.window_weeks if weeks is None else weeks,
            period_start=period_start,
            period_end=period_end,
            run_date=run_date,
        )
    except WindowError as exc:
        return _fail("config", str(exc))

    if not custom_period and (
        window_weeks < MIN_WINDOW_WEEKS or window_weeks > MAX_WINDOW_WEEKS
    ):
        return _fail("config", "window_weeks must be between 8 and 12")

    export = Path(export_path) if export_path else root / config.settings.export_path
    if not export.is_absolute():
        export = root / export

    # --- ingest ---
    try:
        raw_reviews = load_reviews(export)
    except IngestError as exc:
        return _fail("ingest", str(exc))

    # --- date pre-filter (skip out-of-window rows before langdetect) ---
    raw_in_window, prefilter_dropped = prefilter_raw_reviews(
        raw_reviews,
        resolved_start,
        resolved_end,
    )
    if not raw_in_window:
        return _fail(
            "window",
            "No reviews remain inside the analysis window",
            review_count=0,
            dropped_date_count=prefilter_dropped,
        )

    # --- sanitize (Phase 2; raw rows never skip cleaning) ---
    try:
        sanitized = sanitize_reviews(raw_in_window)
    except SanitizeError as exc:
        return _fail("sanitize", str(exc))

    # --- date window (final pass on sanitized dates) ---
    try:
        filtered = filter_window(
            sanitized,
            period_start=resolved_start,
            period_end=resolved_end,
        )
        windowed = WindowResult(
            reviews=filtered.reviews,
            period_start=resolved_start,
            period_end=resolved_end,
            dropped_date_count=filtered.dropped_date_count + prefilter_dropped,
            window_weeks=window_weeks,
            custom_period=custom_period,
        )
    except WindowError as exc:
        return _fail(
            "window",
            str(exc),
            review_count=0,
            dropped_date_count=prefilter_dropped,
        )

    # --- cluster ---
    try:
        themed = assign_themes(windowed.reviews, config.themes)
    except ClusterError as exc:
        return _fail(
            "cluster",
            str(exc),
            review_count=len(windowed.reviews),
            dropped_date_count=windowed.dropped_date_count,
        )

    # --- rank ---
    try:
        ranked = rank_themes(
            themed,
            config.themes,
            period_end=windowed.period_end,
            top_n=config.settings.top_themes,
        )
    except RankError as exc:
        return _fail(
            "rank",
            str(exc),
            review_count=len(themed),
            dropped_date_count=windowed.dropped_date_count,
        )

    # --- quotes (local) ---
    try:
        quotes = select_quotes(
            themed,
            ranked.top_themes,
            quote_count=config.settings.quote_count,
        )
    except QuoteError as exc:
        return _fail(
            "quotes",
            str(exc),
            review_count=len(themed),
            dropped_date_count=windowed.dropped_date_count,
        )

    # --- weekly report (local-fast for chip switches, Groq for full runs) ---
    groq_client: SupportsChat | None = None
    try:
        if skip_llm:
            pulse = compose_pulse_local(
                themed_reviews=themed,
                top_themes=ranked.top_themes,
                quotes=quotes,
                period_start=windowed.period_start,
                period_end=windowed.period_end,
                max_words=config.settings.max_words,
                review_count=len(themed),
                themes=config.themes,
            )
        else:
            groq_client = client if client is not None else GroqClient(project_root=root)
            pulse = compose_pulse(
                client=groq_client,
                themed_reviews=themed,
                top_themes=ranked.top_themes,
                themes=config.themes,
                quotes=quotes,
                period_start=windowed.period_start,
                period_end=windowed.period_end,
                max_words=config.settings.max_words,
                action_count=config.settings.action_count,
                review_count=len(themed),
            )
    except (ComposeError, GroqError) as exc:
        return _fail(
            "compose",
            str(exc),
            review_count=len(themed),
            dropped_date_count=windowed.dropped_date_count,
        )

    # --- validate ---
    try:
        if skip_llm:
            validation = validate_local(
                pulse=pulse,
                themed_reviews=themed,
                ranked_themes=ranked.ranked_themes,
                top_themes=ranked.top_themes,
                window_weeks=window_weeks,
                period_start=windowed.period_start,
                period_end=windowed.period_end,
                max_words=config.settings.max_words,
                custom_period=custom_period,
            )
        else:
            validation = validate_pulse(
                pulse=pulse,
                themed_reviews=themed,
                ranked_themes=ranked.ranked_themes,
                top_themes=ranked.top_themes,
                window_weeks=window_weeks,
                period_start=windowed.period_start,
                period_end=windowed.period_end,
                max_words=config.settings.max_words,
                client=groq_client,
                project_root=root,
                custom_period=custom_period,
            )
    except Exception as exc:  # noqa: BLE001 - fail closed with stage context
        return _fail(
            "validate",
            str(exc),
            review_count=len(themed),
            dropped_date_count=windowed.dropped_date_count,
        )

    # --- artifacts (success writes all four; failure writes run_summary only) ---
    paths = write_artifacts(
        validation=validation,
        themed_reviews=themed,
        ranked_themes=ranked.ranked_themes,
        top_themes=ranked.top_themes,
        pulse=pulse,
        window_weeks=window_weeks,
        period_start=windowed.period_start,
        period_end=windowed.period_end,
        processed_dir=processed_root,
        output_dir=output_root,
        dropped_date_count=windowed.dropped_date_count,
    )

    pulse_path = str(paths.weekly_pulse) if paths.weekly_pulse else None

    if not validation.passed:
        reason = "; ".join(validation.failures) if validation.failures else "validation failed"
        return RunResult(
            success=False,
            stage="validate",
            reason=reason,
            pulse_path=None,
            review_count=len(themed),
            dropped_date_count=windowed.dropped_date_count,
            validation_passed=False,
            delivery_status="blocked",
        )

    doc_id: str | None = None
    doc_link: str | None = None
    draft_id: str | None = None
    delivery_status = "not_started"
    mcp: SupportsMcp | None = mcp_client

    if enable_docs:
        try:
            if mcp is None:
                mcp = create_mcp_client_from_settings(
                    server_url=config.settings.mcp_server_url,
                    api_key=config.settings.mcp_api_key,
                )
            published = publish_pulse_to_docs(
                pulse,
                document_id=config.settings.doc_id,
                title_prefix=config.settings.doc_title_prefix,
                client=mcp,
                output_dir=output_root,
                dry_run=docs_dry_run,
            )
            doc_id = published.document_id
            doc_link = published.document_url
            delivery_status = "docs_preview" if published.dry_run else "docs_published"
        except (DocsDeliveryError, McpError) as exc:
            update_run_summary_delivery(
                output_root,
                delivery_status="docs_failed",
            )
            return RunResult(
                success=False,
                stage="docs",
                reason=str(exc),
                pulse_path=pulse_path,
                review_count=len(themed),
                dropped_date_count=windowed.dropped_date_count,
                validation_passed=True,
                delivery_status="docs_failed",
            )

    if enable_gmail:
        try:
            if mcp is None:
                mcp = create_mcp_client_from_settings(
                    server_url=config.settings.mcp_server_url,
                    api_key=config.settings.mcp_api_key,
                )
            emailed = send_pulse_email(
                pulse,
                recipient=config.settings.draft_recipient,
                title_prefix=config.settings.doc_title_prefix,
                client=mcp,
                doc_link=doc_link,
                require_doc_link=enable_docs,
                dry_run=gmail_dry_run,
            )
            draft_id = emailed.message_id
            if emailed.dry_run:
                delivery_status = (
                    "email_preview"
                    if delivery_status == "not_started"
                    else f"{delivery_status}+email_preview"
                )
            else:
                delivery_status = (
                    "email_sent"
                    if delivery_status == "not_started"
                    else f"{delivery_status}+email_sent"
                )
        except (GmailDeliveryError, McpError) as exc:
            update_run_summary_delivery(
                output_root,
                delivery_status="gmail_failed",
                doc_id=doc_id,
                doc_link=doc_link,
                draft_id=draft_id,
            )
            return RunResult(
                success=False,
                stage="gmail",
                reason=str(exc),
                pulse_path=pulse_path,
                doc_id=doc_id,
                doc_link=doc_link,
                draft_id=draft_id,
                review_count=len(themed),
                dropped_date_count=windowed.dropped_date_count,
                validation_passed=True,
                delivery_status="gmail_failed",
            )

    if enable_docs or enable_gmail:
        update_run_summary_delivery(
            output_root,
            delivery_status=delivery_status,
            doc_id=doc_id,
            doc_link=doc_link,
            draft_id=draft_id,
        )

    return RunResult(
        success=True,
        stage="complete",
        reason="",
        pulse_path=pulse_path,
        doc_id=doc_id,
        doc_link=doc_link,
        draft_id=draft_id,
        review_count=len(themed),
        dropped_date_count=windowed.dropped_date_count,
        validation_passed=True,
        delivery_status=delivery_status,
    )
