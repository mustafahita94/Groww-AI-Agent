"""Phase 1 ingest tests."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from pulse.ingest import IngestError, load_reviews

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "groww_reviews_sample.csv"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_field_mapping_from_fixture() -> None:
    reviews = load_reviews(FIXTURE_PATH)

    assert len(reviews) == 10
    first = reviews[0]
    assert first.rating == 2
    assert first.title == "KYC still pending"
    assert "KYC verification" in first.text
    assert first.reviewed_at == "2026-11-18"
    assert first.source_fields["reviewer_name"] == "Sample Reviewer A"
    assert first.source_fields["user_email"] == "reviewer.a@example.com"
    assert first.source_fields["device_id"] == "device-sample-001"
    assert "rating" not in first.source_fields
    assert "title" not in first.source_fields
    assert "text" not in first.source_fields
    assert "reviewed_at" not in first.source_fields


def test_skips_rows_without_title_or_text() -> None:
    reviews = load_reviews(FIXTURE_PATH)
    titles = {review.title for review in reviews}
    assert "" not in titles
    assert all(review.title or review.text for review in reviews)
    assert len(reviews) == 10


def test_missing_file_names_expected_path(tmp_path: Path) -> None:
    missing = tmp_path / "missing_groww_reviews.csv"
    with pytest.raises(IngestError, match=re.escape(str(missing))):
        load_reviews(missing)


def test_json_export_mapping(tmp_path: Path) -> None:
    path = tmp_path / "reviews.json"
    path.write_text(
        json.dumps(
            {
                "reviews": [
                    {
                        "score": 1,
                        "reviewTitle": "Payment failed",
                        "content": "UPI deposit failed twice.",
                        "reviewDate": "2026-11-30",
                        "userName": "Sample Reviewer JSON",
                    },
                    {
                        "score": 5,
                        "reviewTitle": "",
                        "content": "",
                        "reviewDate": "2026-11-30",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    reviews = load_reviews(path)
    assert len(reviews) == 1
    assert reviews[0].rating == 1
    assert reviews[0].title == "Payment failed"
    assert reviews[0].text == "UPI deposit failed twice."
    assert reviews[0].reviewed_at == "2026-11-30"
    assert reviews[0].source_fields["userName"] == "Sample Reviewer JSON"


def test_unreadable_format_fails(tmp_path: Path) -> None:
    path = tmp_path / "reviews.txt"
    path.write_text("not a supported export", encoding="utf-8")
    with pytest.raises(IngestError, match="Unreadable export format"):
        load_reviews(path)


def test_no_usable_rows_fails(tmp_path: Path) -> None:
    path = tmp_path / "empty_reviews.csv"
    path.write_text("rating,title,text,reviewed_at\n3,,,\n", encoding="utf-8")
    with pytest.raises(IngestError, match="No usable text rows"):
        load_reviews(path)


def test_ingest_does_not_write_processed_files() -> None:
    processed_before = {
        path.name: path.stat().st_mtime_ns
        for path in (PROJECT_ROOT / "data" / "processed").glob("*")
    }
    load_reviews(FIXTURE_PATH)
    processed_after = {
        path.name: path.stat().st_mtime_ns
        for path in (PROJECT_ROOT / "data" / "processed").glob("*")
    }
    assert processed_after == processed_before
