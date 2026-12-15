"""Keep sanitized reviews inside the configured 8-12 week analysis window."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from pulse.config import MAX_WINDOW_WEEKS, MIN_WINDOW_WEEKS
from pulse.models import SanitizedReview


class WindowError(ValueError):
    """Raised when the date window cannot produce an analysis set."""


@dataclass(frozen=True)
class WindowResult:
    reviews: tuple[SanitizedReview, ...]
    period_start: date
    period_end: date
    dropped_date_count: int


def filter_window(
    reviews: list[SanitizedReview],
    window_weeks: int,
    run_date: date | None = None,
) -> WindowResult:
    """Keep reviews whose dates fall inside the configured window.

    Missing or unparseable dates are dropped and counted. The filtered set
    must be non-empty.
    """

    if window_weeks < MIN_WINDOW_WEEKS or window_weeks > MAX_WINDOW_WEEKS:
        raise WindowError("window_weeks must be between 8 and 12")

    period_end = run_date or date.today()
    period_start = period_end - timedelta(weeks=window_weeks)

    kept: list[SanitizedReview] = []
    dropped_date_count = 0
    for review in reviews:
        reviewed_at = review.reviewed_at
        if reviewed_at is None:
            dropped_date_count += 1
            continue
        if period_start <= reviewed_at <= period_end:
            kept.append(review)
        # Older or future dates are excluded from analysis without counting
        # as missing/unparseable dates.

    if not kept:
        raise WindowError("No reviews remain inside the analysis window")

    return WindowResult(
        reviews=tuple(kept),
        period_start=period_start,
        period_end=period_end,
        dropped_date_count=dropped_date_count,
    )
