"""Write sanitized local artifacts after validation (or failure summaries only)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from pulse.models import PulsePayload, ThemeSummary, ThemedReview
from pulse.pulse_cache import save_pulse
from pulse.validate import ValidationResult


@dataclass(frozen=True)
class ArtifactPaths:
    reviews_sanitized: Path | None
    theme_summary: Path | None
    weekly_pulse: Path | None
    run_summary: Path


def _json_default(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value)!r} is not JSON serializable")


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, default=_json_default) + "\n",
        encoding="utf-8",
    )


def _serialize_review(review: ThemedReview) -> dict[str, Any]:
    """Serialize cleaned themed reviews only — never raw source_fields."""

    return {
        "run_id": review.run_id,
        "rating": review.rating,
        "title": review.title,
        "text": review.text,
        "reviewed_at": review.reviewed_at.isoformat() if review.reviewed_at else None,
        "theme_id": review.theme_id,
        "match_score": review.match_score,
    }


def _serialize_theme(theme: ThemeSummary) -> dict[str, Any]:
    return {
        "theme_id": theme.theme_id,
        "name": theme.name,
        "mention_count": theme.mention_count,
        "share": theme.share,
        "average_rating": theme.average_rating,
        "negative_review_count": theme.negative_review_count,
        "rank": theme.rank,
        "recent_week_count": theme.recent_week_count,
        "score": theme.score,
    }


def _serialize_quote(quote: Any) -> dict[str, Any]:
    return {
        "text": quote.text,
        "rating": quote.rating,
        "theme_id": quote.theme_id,
        "run_id": quote.run_id,
        "source_field": quote.source_field,
    }


def _serialize_action(action: Any) -> dict[str, Any]:
    return {
        "theme_id": action.theme_id,
        "theme_name": action.theme_name,
        "text": action.text,
    }


def _rating_distribution(
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
) -> list[dict[str, Any]]:
    """Star buckets (5→1) with counts and share of rated reviews."""

    counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for review in themed_reviews:
        if review.rating is None:
            continue
        star = int(round(float(review.rating)))
        if star in counts:
            counts[star] += 1
    total = sum(counts.values())
    return [
        {
            "stars": star,
            "count": counts[star],
            "share": (counts[star] / total) if total else 0.0,
        }
        for star in (5, 4, 3, 2, 1)
    ]


def _theme_sentiment(
    theme: ThemeSummary,
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
) -> dict[str, float]:
    """Positive / neutral / negative shares for one theme (from review ratings)."""

    pos = neu = neg = 0
    for review in themed_reviews:
        if review.theme_id != theme.theme_id or review.rating is None:
            continue
        value = float(review.rating)
        if value >= 4:
            pos += 1
        elif value <= 2:
            neg += 1
        else:
            neu += 1
    total = pos + neu + neg
    if total == 0 and theme.mention_count:
        # Fallback when review rows are unavailable: use theme negatives only.
        neg_share = (
            theme.negative_review_count / theme.mention_count
            if theme.mention_count
            else 0.0
        )
        return {
            "positive_share": max(0.0, 1.0 - neg_share),
            "neutral_share": 0.0,
            "negative_share": neg_share,
        }
    if total == 0:
        return {"positive_share": 0.0, "neutral_share": 0.0, "negative_share": 0.0}
    return {
        "positive_share": pos / total,
        "neutral_share": neu / total,
        "negative_share": neg / total,
    }


def build_pulse_latest(
    *,
    pulse: PulsePayload,
    ranked_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    window_weeks: int,
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...] = (),
    delivery_status: str = "not_started",
    doc_id: str | None = None,
    doc_link: str | None = None,
    email_message_id: str | None = None,
) -> dict[str, Any]:
    """Dashboard-ready payload for the Render API / frontend."""

    negative_count = sum(
        1
        for review in themed_reviews
        if review.rating is not None and float(review.rating) <= 2
    )
    if not themed_reviews:
        negative_count = sum(theme.negative_review_count for theme in ranked_themes)

    name_by_id = {theme.theme_id: theme.name for theme in ranked_themes}
    themes_payload: list[dict[str, Any]] = []
    for theme in ranked_themes:
        row = _serialize_theme(theme)
        row.update(_theme_sentiment(theme, themed_reviews))
        themes_payload.append(row)

    top_ids = {theme.theme_id for theme in top_themes}
    top_payload = [row for row in themes_payload if row["theme_id"] in top_ids]
    if not top_payload:
        top_payload = themes_payload[:3]

    quotes_payload: list[dict[str, Any]] = []
    for quote in pulse.quotes:
        row = _serialize_quote(quote)
        row["theme_name"] = name_by_id.get(str(quote.theme_id or ""), "")
        quotes_payload.append(row)

    actions_payload: list[dict[str, Any]] = []
    for action in pulse.actions:
        row = _serialize_action(action)
        if not row.get("theme_name"):
            row["theme_name"] = name_by_id.get(str(action.theme_id or ""), "")
        actions_payload.append(row)

    insights_payload: list[dict[str, Any]] = []
    for theme in top_themes:
        text = (pulse.insights or {}).get(theme.theme_id, "").strip()
        if not text:
            continue
        insights_payload.append(
            {
                "theme_id": theme.theme_id,
                "theme_name": theme.name,
                "text": text,
            }
        )

    body_html = ""
    try:
        from pulse.format_delivery import build_email_html

        body_html = build_email_html(
            pulse,
            doc_link=doc_link,
            title_prefix=str(pulse.title or "Groww Weekly Review Pulse"),
        )
    except Exception:  # noqa: BLE001 - memo HTML is best-effort for the dashboard
        body_html = ""

    return {
        "title": pulse.title,
        "period_start": pulse.period_start.isoformat()
        if isinstance(pulse.period_start, date)
        else str(pulse.period_start),
        "period_end": pulse.period_end.isoformat()
        if isinstance(pulse.period_end, date)
        else str(pulse.period_end),
        "window_weeks": window_weeks,
        "review_count": pulse.review_count,
        "average_rating": pulse.average_rating,
        "negative_review_count": negative_count,
        "rating_distribution": _rating_distribution(themed_reviews),
        "themes": themes_payload,
        "top_themes": top_payload,
        "quotes": quotes_payload,
        "actions": actions_payload,
        "insights": insights_payload,
        "body": pulse.body,
        "body_html": body_html,
        "word_count": pulse.word_count,
        "delivery_status": delivery_status,
        "doc_id": doc_id,
        "doc_link": doc_link,
        "email_message_id": email_message_id,
    }


def build_run_summary(
    *,
    validation: ValidationResult,
    window_weeks: int,
    period_start: date | str,
    period_end: date | str,
    review_count: int,
    dropped_date_count: int = 0,
    ranked_themes: list[ThemeSummary] | tuple[ThemeSummary, ...] = (),
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...] = (),
    pulse: PulsePayload | None = None,
    delivery_status: str | None = None,
) -> dict[str, Any]:
    """Build a sanitized run summary with counts, theme ids, and failure reasons only."""

    if delivery_status is None:
        delivery_status = "not_started" if validation.passed else "blocked"

    summary: dict[str, Any] = {
        "success": validation.passed,
        "validation_passed": validation.passed,
        "local_passed": validation.local_passed,
        "groq_passed": validation.groq_passed,
        "window_weeks": window_weeks,
        "period_start": period_start.isoformat()
        if isinstance(period_start, date)
        else str(period_start),
        "period_end": period_end.isoformat() if isinstance(period_end, date) else str(period_end),
        "review_count": review_count,
        "dropped_date_count": dropped_date_count,
        "theme_ids": [theme.theme_id for theme in ranked_themes],
        "top_theme_ids": [theme.theme_id for theme in top_themes],
        "failures": list(validation.failures),
        "delivery_status": delivery_status,
    }
    if pulse is not None and validation.passed:
        summary["word_count"] = pulse.word_count or 0
        summary["pulse_title"] = pulse.title
    return summary


def write_failure_summary(
    *,
    validation: ValidationResult,
    output_dir: str | Path,
    window_weeks: int,
    period_start: date | str,
    period_end: date | str,
    review_count: int = 0,
    dropped_date_count: int = 0,
    ranked_themes: list[ThemeSummary] | tuple[ThemeSummary, ...] = (),
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...] = (),
) -> ArtifactPaths:
    """Write only run_summary.json on validation failure. Do not publish the pulse."""

    output_root = Path(output_dir)
    run_summary_path = output_root / "run_summary.json"
    summary = build_run_summary(
        validation=validation,
        window_weeks=window_weeks,
        period_start=period_start,
        period_end=period_end,
        review_count=review_count,
        dropped_date_count=dropped_date_count,
        ranked_themes=ranked_themes,
        top_themes=top_themes,
        pulse=None,
        delivery_status="blocked",
    )
    _write_json(run_summary_path, summary)

    weekly_pulse = output_root / "weekly_pulse.md"
    if weekly_pulse.exists():
        # Do not leave a prior successful pulse marked as the current publishable output.
        # Leave file removal to the caller if needed; we simply avoid writing success.
        pass

    return ArtifactPaths(
        reviews_sanitized=None,
        theme_summary=None,
        weekly_pulse=None,
        run_summary=run_summary_path,
    )


def write_artifacts(
    *,
    validation: ValidationResult,
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    ranked_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    pulse: PulsePayload,
    window_weeks: int,
    period_start: date | str,
    period_end: date | str,
    processed_dir: str | Path,
    output_dir: str | Path,
    dropped_date_count: int = 0,
) -> ArtifactPaths:
    """Write the four local artifacts only after local and Groq validation both pass.

    On validation failure, write failure reasons to run_summary.json and skip the
    publishable pulse and cleaned review dumps.
    """

    output_root = Path(output_dir)
    processed_root = Path(processed_dir)

    if not validation.passed:
        return write_failure_summary(
            validation=validation,
            output_dir=output_root,
            window_weeks=window_weeks,
            period_start=period_start,
            period_end=period_end,
            review_count=len(themed_reviews),
            dropped_date_count=dropped_date_count,
            ranked_themes=ranked_themes,
            top_themes=top_themes,
        )

    reviews_path = processed_root / "reviews_sanitized.json"
    theme_path = output_root / "theme_summary.json"
    pulse_path = output_root / "weekly_pulse.md"
    run_summary_path = output_root / "run_summary.json"

    _write_json(reviews_path, [_serialize_review(review) for review in themed_reviews])
    _write_json(theme_path, [_serialize_theme(theme) for theme in ranked_themes])

    pulse_path.parent.mkdir(parents=True, exist_ok=True)
    pulse_path.write_text(pulse.body if pulse.body.endswith("\n") else pulse.body + "\n", encoding="utf-8")

    summary = build_run_summary(
        validation=validation,
        window_weeks=window_weeks,
        period_start=period_start,
        period_end=period_end,
        review_count=len(themed_reviews),
        dropped_date_count=dropped_date_count,
        ranked_themes=ranked_themes,
        top_themes=top_themes,
        pulse=pulse,
        delivery_status="not_started",
    )
    pulse_latest_path = output_root / "pulse_latest.json"
    pulse_latest = build_pulse_latest(
        pulse=pulse,
        ranked_themes=ranked_themes,
        top_themes=top_themes,
        window_weeks=window_weeks,
        themed_reviews=themed_reviews,
        delivery_status="not_started",
    )
    _write_json(pulse_latest_path, pulse_latest)

    # Keep a per-window copy so chip switches (2w↔4w) can reuse without re-running.
    cached_path = save_pulse(output_root, window_weeks, pulse_latest)

    summary["artifacts"] = {
        "reviews_sanitized": str(reviews_path),
        "theme_summary": str(theme_path),
        "weekly_pulse": str(pulse_path),
        "pulse_latest": str(pulse_latest_path),
        "pulse_cache": str(cached_path),
    }
    _write_json(run_summary_path, summary)

    return ArtifactPaths(
        reviews_sanitized=reviews_path,
        theme_summary=theme_path,
        weekly_pulse=pulse_path,
        run_summary=run_summary_path,
    )


def update_run_summary_delivery(
    output_dir: str | Path,
    *,
    delivery_status: str,
    doc_id: str | None = None,
    doc_link: str | None = None,
    draft_id: str | None = None,
) -> Path | None:
    """Patch run_summary.json after Docs/Gmail delivery completes or fails."""

    path = Path(output_dir) / "run_summary.json"
    if not path.exists():
        return None

    summary = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(summary, dict):
        return None

    summary["delivery_status"] = delivery_status
    if doc_id:
        summary["doc_id"] = doc_id
    if doc_link:
        summary["doc_link"] = doc_link
    if draft_id:
        summary["email_message_id"] = draft_id
    _write_json(path, summary)

    pulse_latest_path = Path(output_dir) / "pulse_latest.json"
    if pulse_latest_path.exists():
        try:
            latest = json.loads(pulse_latest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            latest = None
        if isinstance(latest, dict):
            latest["delivery_status"] = delivery_status
            if doc_id:
                latest["doc_id"] = doc_id
            if doc_link:
                latest["doc_link"] = doc_link
            if draft_id:
                latest["email_message_id"] = draft_id
            _write_json(pulse_latest_path, latest)

    return path
