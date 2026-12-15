"""Load public Play Store review exports into raw review records."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from pulse.models import RawReview

RATING_KEYS = ("rating", "score", "star_rating", "stars")
TITLE_KEYS = ("title", "review_title", "reviewTitle")
TEXT_KEYS = ("text", "review", "content", "body", "review_text", "reviewText", "comment")
DATE_KEYS = (
    "reviewed_at",
    "date",
    "review_date",
    "reviewDate",
    "at",
    "created_at",
    "createdAt",
)


class IngestError(ValueError):
    """Raised when a public export cannot be loaded into raw reviews."""


def _normalize_key(key: str) -> str:
    return "".join(ch for ch in key.strip().lower() if ch.isalnum() or ch == "_")


def _find_value(row: dict[str, Any], candidates: tuple[str, ...]) -> Any:
    normalized = {_normalize_key(str(key)): value for key, value in row.items()}
    for candidate in candidates:
        key = _normalize_key(candidate)
        if key in normalized:
            return normalized[key]
    return None


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text


def _as_rating(value: Any) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if number.is_integer():
        return int(number)
    return number


def _as_reviewed_at(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _row_to_review(row: dict[str, Any]) -> RawReview | None:
    title = _as_text(_find_value(row, TITLE_KEYS))
    text = _as_text(_find_value(row, TEXT_KEYS))
    if not title and not text:
        return None

    mapped_keys = set()
    for group in (RATING_KEYS, TITLE_KEYS, TEXT_KEYS, DATE_KEYS):
        for candidate in group:
            mapped_keys.add(_normalize_key(candidate))

    source_fields: dict[str, Any] = {}
    for key, value in row.items():
        if _normalize_key(str(key)) in mapped_keys:
            continue
        source_fields[str(key)] = value

    return RawReview(
        rating=_as_rating(_find_value(row, RATING_KEYS)),
        title=title,
        text=text,
        reviewed_at=_as_reviewed_at(_find_value(row, DATE_KEYS)),
        source_fields=source_fields,
    )


def _load_csv(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise IngestError(f"Unreadable export format: {path}")
        return [dict(row) for row in reader]


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)

    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        for key in ("reviews", "data", "items", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                rows = value
                break
        else:
            raise IngestError(f"Unreadable export format: {path}")
    else:
        raise IngestError(f"Unreadable export format: {path}")

    if not all(isinstance(row, dict) for row in rows):
        raise IngestError(f"Unreadable export format: {path}")
    return rows


def load_reviews(export_path: str | Path) -> list[RawReview]:
    """Load a local public CSV or JSON export into raw review records.

    This stage does not clean identity fields, redact text, write processed
    files, or apply the 8-12 week window.
    """

    path = Path(export_path)
    if not path.is_file():
        raise IngestError(f"Export file not found: {path}")

    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            rows = _load_csv(path)
        elif suffix == ".json":
            rows = _load_json(path)
        else:
            raise IngestError(f"Unreadable export format: {path}")
    except IngestError:
        raise
    except (OSError, UnicodeError, csv.Error, json.JSONDecodeError) as exc:
        raise IngestError(f"Unreadable export format: {path}") from exc

    reviews: list[RawReview] = []
    for row in rows:
        review = _row_to_review(row)
        if review is not None:
            reviews.append(review)

    if not reviews:
        raise IngestError(f"No usable text rows in export: {path}")

    return reviews
