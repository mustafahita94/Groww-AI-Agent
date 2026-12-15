"""Keep reviews inside the configured analysis window (weeks or custom dates)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from pulse.config import MAX_WINDOW_WEEKS, MIN_WINDOW_WEEKS
from pulse.models import RawReview, SanitizedReview
from pulse.sanitize import _parse_reviewed_at

# Custom ranges may be shorter than the preset 8–12 week band for faster runs.
MAX_CUSTOM_WINDOW_DAYS = MAX_WINDOW_WEEKS * 7
MIN_CUSTOM_WINDOW_DAYS = 1


class WindowError(ValueError):
    """Raised when the date window cannot produce an analysis set."""


@dataclass(frozen=True)
class WindowResult:
    reviews: tuple[SanitizedReview, ...]
    period_start: date
    period_end: date
    dropped_date_count: int
    window_weeks: int
    custom_period: bool = False


def weeks_from_period(period_start: date, period_end: date) -> int:
    """Report weeks as a whole number covering the inclusive period."""

    days = (period_end - period_start).days
    if days < 0:
        raise WindowError("period_start must be on or before period_end")
    return max(1, math.ceil(days / 7))


def resolve_period(
    *,
    window_weeks: int | None = None,
    period_start: date | None = None,
    period_end: date | None = None,
    run_date: date | None = None,
) -> tuple[date, date, int, bool]:
    """Resolve an analysis period from week presets or explicit dates.

    Returns ``(period_start, period_end, window_weeks, custom_period)``.
    """

    if period_start is not None or period_end is not None:
        if period_start is None or period_end is None:
            raise WindowError("Both period_start and period_end are required for a custom range")
        if period_start > period_end:
            raise WindowError("period_start must be on or before period_end")
        span_days = (period_end - period_start).days
        if span_days < MIN_CUSTOM_WINDOW_DAYS:
            raise WindowError("Custom range must cover at least 1 day")
        if span_days > MAX_CUSTOM_WINDOW_DAYS:
            raise WindowError(
                f"Custom range cannot exceed {MAX_WINDOW_WEEKS} weeks "
                f"({MAX_CUSTOM_WINDOW_DAYS} days)"
            )
        weeks = weeks_from_period(period_start, period_end)
        return period_start, period_end, weeks, True

    weeks = window_weeks if window_weeks is not None else MIN_WINDOW_WEEKS
    if weeks < MIN_WINDOW_WEEKS or weeks > MAX_WINDOW_WEEKS:
        raise WindowError(
            f"window_weeks must be between {MIN_WINDOW_WEEKS} and {MAX_WINDOW_WEEKS}"
        )
    end = run_date or date.today()
    start = end - timedelta(weeks=weeks)
    return start, end, weeks, False


def prefilter_raw_reviews(
    reviews: list[RawReview],
    period_start: date,
    period_end: date,
) -> tuple[list[RawReview], int]:
    """Drop out-of-window raw rows before expensive sanitization."""

    kept: list[RawReview] = []
    dropped_date_count = 0
    for review in reviews:
        reviewed_at = _parse_reviewed_at(review.reviewed_at)
        if reviewed_at is None:
            dropped_date_count += 1
            continue
        if period_start <= reviewed_at <= period_end:
            kept.append(review)
    return kept, dropped_date_count


def filter_window(
    reviews: list[SanitizedReview],
    window_weeks: int | None = None,
    run_date: date | None = None,
    *,
    period_start: date | None = None,
    period_end: date | None = None,
) -> WindowResult:
    """Keep reviews whose dates fall inside the configured window.

    Missing or unparseable dates are dropped and counted. The filtered set
    must be non-empty. Pass ``period_start`` and ``period_end`` together for a
    custom range; otherwise ``window_weeks`` (8–12) is required.
    """

    start, end, weeks, custom = resolve_period(
        window_weeks=window_weeks,
        period_start=period_start,
        period_end=period_end,
        run_date=run_date,
    )

    kept: list[SanitizedReview] = []
    dropped_date_count = 0
    for review in reviews:
        reviewed_at = review.reviewed_at
        if reviewed_at is None:
            dropped_date_count += 1
            continue
        if start <= reviewed_at <= end:
            kept.append(review)

    if not kept:
        raise WindowError("No reviews remain inside the analysis window")

    return WindowResult(
        reviews=tuple(kept),
        period_start=start,
        period_end=end,
        dropped_date_count=dropped_date_count,
        window_weeks=weeks,
        custom_period=custom,
    )
