"""Phase 2 date-window tests."""

from __future__ import annotations

from datetime import date

import pytest

from pulse.models import RawReview, SanitizedReview
from pulse.window import (
    WindowError,
    filter_window,
    prefilter_raw_reviews,
    resolve_period,
)


def _review(reviewed_at: date | None, run_id: str = "r1") -> SanitizedReview:
    return SanitizedReview(
        run_id=run_id,
        rating=2,
        title="Withdrawal delayed again today",
        text="Withdrawal to my bank is still pending and the payment status has not changed.",
        reviewed_at=reviewed_at,
    )


def test_excludes_reviews_older_than_window() -> None:
    run_date = date(2026, 12, 12)
    result = filter_window(
        [
            _review(date(2026, 12, 1), "in-window"),
            _review(date(2026, 8, 1), "too-old"),
            _review(date(2026, 7, 15), "also-old"),
        ],
        window_weeks=10,
        run_date=run_date,
    )

    assert [review.run_id for review in result.reviews] == ["in-window"]
    assert result.period_end == run_date
    assert result.period_start == date(2026, 10, 3)
    assert result.dropped_date_count == 0
    assert result.window_weeks == 10
    assert result.custom_period is False


def test_drops_missing_dates_and_counts_them() -> None:
    run_date = date(2026, 12, 12)
    result = filter_window(
        [
            _review(date(2026, 11, 18), "kept"),
            _review(None, "missing"),
        ],
        window_weeks=10,
        run_date=run_date,
    )

    assert len(result.reviews) == 1
    assert result.reviews[0].run_id == "kept"
    assert result.dropped_date_count == 1


def test_rejects_week_counts_outside_8_to_12() -> None:
    review = _review(date(2026, 11, 18))
    with pytest.raises(WindowError, match="window_weeks must be between 8 and 12"):
        filter_window([review], window_weeks=7, run_date=date(2026, 12, 12))
    with pytest.raises(WindowError, match="window_weeks must be between 8 and 12"):
        filter_window([review], window_weeks=13, run_date=date(2026, 12, 12))


def test_empty_window_fails() -> None:
    with pytest.raises(WindowError, match="No reviews remain inside the analysis window"):
        filter_window(
            [
                _review(date(2026, 1, 1), "old"),
                _review(None, "missing"),
            ],
            window_weeks=10,
            run_date=date(2026, 12, 12),
        )


def test_inclusive_period_boundaries() -> None:
    run_date = date(2026, 12, 12)
    period_start = date(2026, 10, 3)
    result = filter_window(
        [
            _review(period_start, "on-start"),
            _review(run_date, "on-end"),
        ],
        window_weeks=10,
        run_date=run_date,
    )

    assert [review.run_id for review in result.reviews] == ["on-start", "on-end"]
    assert result.period_start == period_start
    assert result.period_end == run_date


def test_custom_period_start_end() -> None:
    result = filter_window(
        [
            _review(date(2026, 11, 20), "kept"),
            _review(date(2026, 10, 1), "too-old"),
            _review(date(2026, 12, 10), "too-new"),
        ],
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
    )

    assert [review.run_id for review in result.reviews] == ["kept"]
    assert result.period_start == date(2026, 11, 1)
    assert result.period_end == date(2026, 11, 30)
    assert result.custom_period is True
    assert result.window_weeks == 5


def test_custom_period_rejects_oversized_span() -> None:
    with pytest.raises(WindowError, match="cannot exceed"):
        resolve_period(
            period_start=date(2026, 1, 1),
            period_end=date(2026, 6, 1),
        )


def test_prefilter_raw_reviews() -> None:
    kept, dropped = prefilter_raw_reviews(
        [
            RawReview(rating=1, title="a", text="enough words here for a review body", reviewed_at="2026-11-15"),
            RawReview(rating=1, title="b", text="enough words here for a review body", reviewed_at="2026-01-01"),
            RawReview(rating=1, title="c", text="enough words here for a review body", reviewed_at=None),
        ],
        date(2026, 11, 1),
        date(2026, 11, 30),
    )
    assert len(kept) == 1
    assert kept[0].title == "a"
    assert dropped == 1
