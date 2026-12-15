"""Phase 2 sanitize tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from pulse.ingest import load_reviews
from pulse.models import RawReview
from pulse.sanitize import (
    MIN_REVIEW_WORDS,
    REDACTION_MARKER,
    SanitizeError,
    remove_emojis,
    sanitize_reviews,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "groww_reviews_sample.csv"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _raw(
    *,
    rating: int = 2,
    title: str = "",
    text: str = "",
    reviewed_at: str | None = "2026-11-18",
    source_fields: dict | None = None,
) -> RawReview:
    return RawReview(
        rating=rating,
        title=title,
        text=text,
        reviewed_at=reviewed_at,
        source_fields=source_fields or {},
    )


def test_drops_identity_fields_from_fixture() -> None:
    raw = load_reviews(FIXTURE_PATH)
    sanitized = sanitize_reviews(raw)

    assert sanitized
    for review in sanitized:
        payload = f"{review.run_id} {review.title} {review.text}"
        assert "Sample Reviewer" not in payload
        assert "reviewer." not in payload
        assert "device-sample" not in payload
        assert "user-sample" not in payload
        assert "example.com/profile" not in payload
        assert not hasattr(review, "source_fields")


def test_redacts_identifiers_in_title_and_text() -> None:
    reviews = sanitize_reviews(
        [
            _raw(
                title="Call support",
                text=(
                    "Please call 9876500000 or write to reviewer.i@example.com "
                    "about the failed UPI deposit to user@paytm and PAN ABCDE1234F "
                    "or card 4111 1111 1111 1111. Also see "
                    "https://example.com/help?email=reviewer.i@example.com"
                ),
            )
        ]
    )

    assert len(reviews) == 1
    combined = f"{reviews[0].title} {reviews[0].text}"
    assert "9876500000" not in combined
    assert "reviewer.i@example.com" not in combined
    assert "user@paytm" not in combined
    assert "ABCDE1234F" not in combined
    assert "4111 1111 1111 1111" not in combined
    assert "email=reviewer.i@example.com" not in combined
    assert combined.count(REDACTION_MARKER) >= 4
    assert reviews[0].run_id


def test_removes_emojis_from_title_and_text() -> None:
    cleaned = remove_emojis("App keeps crashing 😡 please fix 🔥 soon")
    assert "😡" not in cleaned
    assert "🔥" not in cleaned
    assert "App keeps crashing please fix soon" == cleaned

    reviews = sanitize_reviews(
        [
            _raw(
                title="App keeps crashing 😡",
                text="The app crashes on launch and customer support has not replied about the statement screen 🔥🔥",
            )
        ]
    )
    assert len(reviews) == 1
    assert "😡" not in reviews[0].title
    assert "🔥" not in reviews[0].text
    assert "App keeps crashing" in reviews[0].title
    assert "statement screen" in reviews[0].text


def test_discards_reviews_under_eight_words() -> None:
    reviews = sanitize_reviews(
        [
            _raw(title="Bad", text="Too short"),
            _raw(
                title="Withdrawal delayed again today",
                text="Withdrawal to my bank is still pending and the payment status has not changed.",
            ),
        ]
    )

    assert len(reviews) == 1
    assert "Withdrawal delayed" in reviews[0].title
    assert MIN_REVIEW_WORDS == 8


def test_discards_non_english_reviews() -> None:
    reviews = sanitize_reviews(
        [
            _raw(
                title="Aplicación lenta",
                text="La aplicación se cierra constantemente y el soporte no responde nunca a mis mensajes.",
            ),
            _raw(
                title="Withdrawal delayed",
                text="Withdrawal to my bank is still pending and the payment status has not changed.",
            ),
        ]
    )

    assert len(reviews) == 1
    assert reviews[0].title == "Withdrawal delayed"


def test_emoji_only_or_short_after_cleaning_is_discarded() -> None:
    with pytest.raises(SanitizeError, match="No usable reviews remain"):
        sanitize_reviews([_raw(title="👍🔥", text="😀😀😀")])


def test_sanitize_does_not_write_processed_files() -> None:
    processed_before = {
        path.name: path.stat().st_mtime_ns
        for path in (PROJECT_ROOT / "data" / "processed").glob("*")
    }
    sanitize_reviews(load_reviews(FIXTURE_PATH))
    processed_after = {
        path.name: path.stat().st_mtime_ns
        for path in (PROJECT_ROOT / "data" / "processed").glob("*")
    }
    assert processed_after == processed_before
