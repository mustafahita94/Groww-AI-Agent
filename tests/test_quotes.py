"""Phase 4 local quote selection tests."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from pulse.cluster import assign_themes
from pulse.config import load_config
from pulse.ingest import load_reviews
from pulse.models import ThemeSummary, ThemedReview
from pulse.quotes import QuoteError, select_quotes, verify_quote_against_reviews
from pulse.rank import rank_themes
from pulse.sanitize import REDACTION_MARKER, sanitize_reviews
from pulse.window import filter_window

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "groww_reviews_sample.csv"
RUN_DATE = date(2026, 12, 12)


def _themed_fixture() -> tuple[list[ThemedReview], tuple[ThemeSummary, ...]]:
    config = load_config()
    raw = load_reviews(FIXTURE_PATH)
    sanitized = sanitize_reviews(raw)
    windowed = filter_window(sanitized, window_weeks=10, run_date=RUN_DATE)
    themed = assign_themes(windowed.reviews, config.themes)
    ranked = rank_themes(themed, config.themes, period_end=windowed.period_end, top_n=3)
    return themed, ranked.top_themes


def _review(
    *,
    run_id: str,
    theme_id: str,
    title: str,
    text: str,
    rating: float | int | None = 2,
) -> ThemedReview:
    return ThemedReview(
        run_id=run_id,
        rating=rating,
        title=title,
        text=text,
        reviewed_at=date(2026, 11, 18),
        theme_id=theme_id,
        match_score=2.0,
    )


def _theme(theme_id: str, name: str, rank: int = 1) -> ThemeSummary:
    return ThemeSummary(
        theme_id=theme_id,
        name=name,
        mention_count=1,
        share=0.3,
        average_rating=2.0,
        negative_review_count=1,
        rank=rank,
    )


def test_quotes_are_contiguous_spans_from_sanitized_themed_reviews() -> None:
    themed, top = _themed_fixture()
    quotes = select_quotes(themed, top, quote_count=3)

    assert len(quotes) == 3
    for quote in quotes:
        assert verify_quote_against_reviews(quote, themed)
        source = next(review for review in themed if review.run_id == quote.run_id)
        field = source.title if quote.source_field == "title" else source.text
        assert quote.text in field
        assert "Sample Reviewer" not in quote.text
        assert "device-sample" not in quote.text


def test_quote_spans_are_at_least_eight_words() -> None:
    themed, top = _themed_fixture()
    quotes = select_quotes(themed, top, quote_count=3)
    for quote in quotes:
        assert len(quote.text.split()) >= 8


def test_redaction_only_spans_are_skipped() -> None:
    reviews = [
        _review(
            run_id="redacted-only",
            theme_id="payments_withdrawals",
            title="Contact left",
            text=f"{REDACTION_MARKER} {REDACTION_MARKER} {REDACTION_MARKER} {REDACTION_MARKER}",
            rating=1,
        ),
        _review(
            run_id="usable-payments",
            theme_id="payments_withdrawals",
            title="UPI deposit failed twice today",
            text="UPI deposit failed twice during add money and the funds were not credited to my wallet.",
            rating=1,
        ),
        _review(
            run_id="usable-support",
            theme_id="app_support",
            title="App keeps crashing on launch",
            text="The app crashes on launch and customer support has not replied about the statement screen issue.",
            rating=2,
        ),
        _review(
            run_id="usable-funds",
            theme_id="funds_ipo",
            title="SIP date moved unexpectedly",
            text="The mutual fund SIP was debited late and the NAV shown on the folio screen was unclear.",
            rating=2,
        ),
    ]
    top = (
        _theme("payments_withdrawals", "Payments, deposits, and withdrawals", 1),
        _theme("app_support", "App reliability, UX, and support", 2),
        _theme("funds_ipo", "Mutual funds, SIPs, and IPO", 3),
    )

    quotes = select_quotes(reviews, top, quote_count=3)
    assert len(quotes) == 3
    assert all(REDACTION_MARKER not in quote.text or quote.text.count(REDACTION_MARKER) < 3 for quote in quotes)
    assert all(quote.run_id != "redacted-only" for quote in quotes)


def test_invented_text_is_not_used() -> None:
    themed, top = _themed_fixture()
    quotes = select_quotes(themed, top, quote_count=3)
    for quote in quotes:
        assert verify_quote_against_reviews(quote, themed)


def test_prefers_one_quote_per_top_theme_when_possible() -> None:
    reviews = [
        _review(
            run_id="p1",
            theme_id="payments_withdrawals",
            title="Withdrawal delayed again this week",
            text="Withdrawal to my bank is still pending and the payment status has not changed for days.",
        ),
        _review(
            run_id="s1",
            theme_id="app_support",
            title="App freezes on the statement screen",
            text="The statement screen freezes every morning and customer support has not fixed the lag yet.",
        ),
        _review(
            run_id="f1",
            theme_id="funds_ipo",
            title="IPO allotment status is confusing",
            text="The IPO allotment status stayed pending and the mutual fund folio details looked wrong.",
        ),
    ]
    top = (
        _theme("payments_withdrawals", "Payments, deposits, and withdrawals", 1),
        _theme("app_support", "App reliability, UX, and support", 2),
        _theme("funds_ipo", "Mutual funds, SIPs, and IPO", 3),
    )
    quotes = select_quotes(reviews, top, quote_count=3)
    assert {quote.theme_id for quote in quotes} == {
        "payments_withdrawals",
        "app_support",
        "funds_ipo",
    }


def test_fails_when_fewer_than_three_usable_quotes() -> None:
    reviews = [
        _review(
            run_id="short-1",
            theme_id="payments_withdrawals",
            title="Bad",
            text="Too short.",
        ),
        _review(
            run_id="short-2",
            theme_id="app_support",
            title="Also bad",
            text="Still short text.",
        ),
    ]
    top = (
        _theme("payments_withdrawals", "Payments, deposits, and withdrawals", 1),
        _theme("app_support", "App reliability, UX, and support", 2),
        _theme("funds_ipo", "Mutual funds, SIPs, and IPO", 3),
    )
    with pytest.raises(QuoteError, match="Fewer than 3 usable quotes"):
        select_quotes(reviews, top, quote_count=3)
