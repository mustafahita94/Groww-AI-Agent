"""Shared records for the weekly review pulse pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class RawReview:
    """Review imported from a public export, before identity fields are dropped."""

    rating: int | float | None
    title: str
    text: str
    reviewed_at: str | date | None
    source_fields: dict[str, Any] = field(default_factory=dict)


@dataclass
class SanitizedReview:
    """Review after identity fields are dropped and text is redacted."""

    run_id: str
    rating: int | float | None
    title: str
    text: str
    reviewed_at: date | None


@dataclass
class ThemedReview:
    """Sanitized review assigned to one primary theme."""

    run_id: str
    rating: int | float | None
    title: str
    text: str
    reviewed_at: date | None
    theme_id: str
    match_score: float


@dataclass
class ThemeSummary:
    """Ranked theme metrics used by the pulse and the local theme summary."""

    theme_id: str
    name: str
    mention_count: int
    share: float
    average_rating: float
    negative_review_count: int
    rank: int
    recent_week_count: int = 0
    score: float = 0.0


@dataclass
class Quote:
    """Verbatim anonymized span selected from a sanitized review."""

    text: str
    rating: int | float | None
    theme_id: str
    run_id: str
    source_field: str


@dataclass
class ActionIdea:
    """Concrete next step grounded in one highlighted theme."""

    theme_id: str
    theme_name: str
    text: str


@dataclass
class PulsePayload:
    """Validated weekly note content and rendered body."""

    title: str
    period_start: date | str
    period_end: date | str
    review_count: int
    average_rating: float
    top_themes: list[ThemeSummary] = field(default_factory=list)
    quotes: list[Quote] = field(default_factory=list)
    actions: list[ActionIdea] = field(default_factory=list)
    insights: dict[str, str] = field(default_factory=dict)
    body: str = ""
    word_count: int = 0


@dataclass
class RunResult:
    """Outcome of one weekly pipeline run."""

    success: bool
    stage: str
    reason: str = ""
    pulse_path: str | None = None
    doc_id: str | None = None
    doc_link: str | None = None
    draft_id: str | None = None
    review_count: int = 0
    dropped_date_count: int = 0
    validation_passed: bool = False
    delivery_status: str = "not_started"
