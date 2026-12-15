"""Phase 3 theme clustering and ranking tests."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from pulse.cluster import ClusterError, assign_themes, build_matching_text
from pulse.config import ThemeConfig, load_config
from pulse.ingest import load_reviews
from pulse.models import SanitizedReview, ThemedReview
from pulse.rank import RankError, rank_themes
from pulse.sanitize import REDACTION_MARKER, sanitize_reviews
from pulse.window import filter_window

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "groww_reviews_sample.csv"
RUN_DATE = date(2026, 12, 12)


def _themes() -> tuple[ThemeConfig, ...]:
    return load_config().themes


def _sanitized_fixture_reviews() -> list[SanitizedReview]:
    raw = load_reviews(FIXTURE_PATH)
    sanitized = sanitize_reviews(raw)
    windowed = filter_window(sanitized, window_weeks=10, run_date=RUN_DATE)
    return list(windowed.reviews)


def _review(
    *,
    run_id: str,
    title: str,
    text: str,
    rating: float | int | None = 2,
    reviewed_at: date | None = date(2026, 11, 18),
) -> SanitizedReview:
    return SanitizedReview(
        run_id=run_id,
        rating=rating,
        title=title,
        text=text,
        reviewed_at=reviewed_at,
    )


def test_clustering_uses_sanitized_fixture_not_raw_identity() -> None:
    reviews = _sanitized_fixture_reviews()
    assert reviews
    for review in reviews:
        blob = f"{review.title} {review.text}"
        assert "Sample Reviewer" not in blob
        assert "device-sample" not in blob
        assert not hasattr(review, "source_fields")

    themed = assign_themes(reviews, _themes())
    assert len(themed) == len(reviews)
    assert all(isinstance(item, ThemedReview) for item in themed)


def test_every_cleaned_review_receives_one_theme() -> None:
    themed = assign_themes(_sanitized_fixture_reviews(), _themes())
    theme_ids = {theme.id for theme in _themes()}
    assert themed
    for review in themed:
        assert review.theme_id in theme_ids
        assert review.match_score >= 0


def test_redaction_markers_do_not_drive_theme_assignment() -> None:
    themes = _themes()
    matching = build_matching_text(
        "Contact left in review",
        f"Please call {REDACTION_MARKER} or write to {REDACTION_MARKER} about the failed UPI deposit.",
    )
    assert REDACTION_MARKER.lower() not in matching
    assert "upi" in matching
    assert "deposit" in matching

    themed = assign_themes(
        [
            _review(
                run_id="redacted-upi",
                title="Contact left in review",
                text=(
                    f"Please call {REDACTION_MARKER} or write to {REDACTION_MARKER} "
                    "about the failed UPI deposit."
                ),
            )
        ],
        themes,
    )
    assert themed[0].theme_id == "payments_withdrawals"


def test_result_contains_at_most_five_themes() -> None:
    themed = assign_themes(_sanitized_fixture_reviews(), _themes())
    theme_ids = {review.theme_id for review in themed}
    assert len(theme_ids) <= 5
    assert theme_ids <= {theme.id for theme in _themes()}


def test_fixture_reviews_cluster_into_groww_themes_or_subset() -> None:
    themed = assign_themes(_sanitized_fixture_reviews(), _themes())
    expected = {
        "onboarding_kyc",
        "payments_withdrawals",
        "trading_orders",
        "funds_ipo",
        "app_support",
    }
    assigned = {review.theme_id for review in themed}
    assert assigned
    assert assigned <= expected


def test_unmatched_review_stays_inside_five_theme_set() -> None:
    themed = assign_themes(
        [
            _review(
                run_id="unmatched",
                title="General product feedback today",
                text="The overall experience feels average and nothing specific stands out clearly.",
            )
        ],
        _themes(),
    )
    assert themed[0].theme_id in {theme.id for theme in _themes()}


def test_sixth_theme_config_fails() -> None:
    themes = list(_themes()) + [
        ThemeConfig(
            id="extra_theme",
            name="Extra Theme",
            order=6,
            match_phrases=("extra",),
        )
    ]
    with pytest.raises(ClusterError, match="at most 5 themes"):
        assign_themes(_sanitized_fixture_reviews(), themes)


def test_top_three_are_subset_of_clustered_themes() -> None:
    themes = _themes()
    themed = assign_themes(_sanitized_fixture_reviews(), themes)
    result = rank_themes(themed, themes, period_end=RUN_DATE, top_n=3)

    clustered_ids = {review.theme_id for review in themed}
    ranked_ids = {item.theme_id for item in result.ranked_themes}
    top_ids = {item.theme_id for item in result.top_themes}

    assert ranked_ids == clustered_ids
    assert top_ids <= clustered_ids
    assert len(result.top_themes) == min(3, len(result.ranked_themes))
    assert len(result.ranked_themes) <= 5


def test_theme_summaries_include_required_metrics() -> None:
    themes = _themes()
    themed = assign_themes(_sanitized_fixture_reviews(), themes)
    result = rank_themes(themed, themes, period_end=RUN_DATE, top_n=3)

    assert result.ranked_themes
    for index, summary in enumerate(result.ranked_themes, start=1):
        assert summary.rank == index
        assert summary.mention_count > 0
        assert 0 < summary.share <= 1
        assert summary.average_rating >= 0
        assert summary.negative_review_count >= 0
        assert summary.recent_week_count >= 0
        assert summary.score == (
            summary.mention_count
            + (summary.negative_review_count * 1.5)
            + (summary.recent_week_count * 0.5)
        )


def test_ranking_follows_score_and_tie_break_rules() -> None:
    themes = _themes()
    themed = [
        ThemedReview(
            run_id="a1",
            rating=1,
            title="Withdrawal delayed",
            text="Withdrawal to my bank is still pending and the payment status has not changed.",
            reviewed_at=date(2026, 12, 10),
            theme_id="payments_withdrawals",
            match_score=2.0,
        ),
        ThemedReview(
            run_id="a2",
            rating=2,
            title="UPI deposit failed",
            text="UPI deposit failed twice during add money and the funds were not credited.",
            reviewed_at=date(2026, 12, 11),
            theme_id="payments_withdrawals",
            match_score=3.0,
        ),
        ThemedReview(
            run_id="b1",
            rating=1,
            title="App keeps crashing",
            text="The app crashes on launch and customer support has not replied about the statement screen.",
            reviewed_at=date(2026, 12, 8),
            theme_id="app_support",
            match_score=2.0,
        ),
        ThemedReview(
            run_id="c1",
            rating=3,
            title="SIP date moved",
            text="The mutual fund SIP was debited late and the NAV shown was unclear.",
            reviewed_at=date(2026, 10, 20),
            theme_id="funds_ipo",
            match_score=3.0,
        ),
    ]

    result = rank_themes(themed, themes, period_end=RUN_DATE, top_n=3)
    assert [item.theme_id for item in result.ranked_themes] == [
        "payments_withdrawals",
        "app_support",
        "funds_ipo",
    ]
    assert [item.theme_id for item in result.top_themes] == [
        "payments_withdrawals",
        "app_support",
        "funds_ipo",
    ]

    # Same score: lower average rating wins, then theme name.
    tied = [
        ThemedReview(
            run_id="t1",
            rating=2,
            title="KYC still pending",
            text="Account opening is stuck on KYC verification after submitted details were reviewed.",
            reviewed_at=date(2026, 11, 1),
            theme_id="onboarding_kyc",
            match_score=2.0,
        ),
        ThemedReview(
            run_id="t2",
            rating=4,
            title="Order not executed",
            text="The sell order stayed open and the chart price did not match the execution.",
            reviewed_at=date(2026, 11, 1),
            theme_id="trading_orders",
            match_score=2.0,
        ),
    ]
    tied_result = rank_themes(tied, themes, period_end=RUN_DATE, top_n=2)
    assert [item.theme_id for item in tied_result.ranked_themes] == [
        "onboarding_kyc",
        "trading_orders",
    ]


def test_rank_fails_without_themed_reviews() -> None:
    with pytest.raises(RankError, match="No themed reviews"):
        rank_themes([], _themes(), period_end=RUN_DATE)
