"""Drop identity fields, redact sensitive text, and filter noisy reviews."""

from __future__ import annotations

import re
import uuid
from datetime import date

from dateutil import parser as date_parser
from langdetect import DetectorFactory, LangDetectException, detect

from pulse.models import RawReview, SanitizedReview

DetectorFactory.seed = 0

MIN_REVIEW_WORDS = 8
REDACTION_MARKER = "[REDACTED]"

EMAIL_RE = re.compile(
    r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"
)
PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?91[\s-]*)?[6-9]\d{9}(?!\w)"
)
UPI_RE = re.compile(
    r"\b[a-zA-Z0-9._-]{2,}@(?:upi|oksbi|okhdfcbank|okicici|okaxis|paytm|ybl|ibl|axl)\b",
    re.IGNORECASE,
)
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
CARD_OR_ACCOUNT_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
URL_WITH_PERSONAL_QUERY_RE = re.compile(
    r"https?://[^\s]+?(?:\?|&)(?:[^\s]*?(?:email|e-mail|phone|mobile|uid|user|account|pan|aadhaar|aadhar)[^\s]*)",
    re.IGNORECASE,
)
EMOJI_RE = re.compile(
    "["
    "\U0001F1E0-\U0001F1FF"  # flags
    "\U0001F300-\U0001F5FF"  # symbols & pictographs
    "\U0001F600-\U0001F64F"  # emoticons
    "\U0001F680-\U0001F6FF"  # transport
    "\U0001F700-\U0001F77F"  # alchemical
    "\U0001F780-\U0001F7FF"  # geometric
    "\U0001F800-\U0001F8FF"  # arrows
    "\U0001F900-\U0001F9FF"  # supplemental
    "\U0001FA00-\U0001FA6F"  # chess
    "\U0001FA70-\U0001FAFF"  # symbols extended
    "\U00002702-\U000027B0"  # dingbats
    "\U000024C2-\U0001F251"  # enclosed
    "\U0000FE00-\U0000FE0F"  # variation selectors
    "\U0000200D"  # zero-width joiner
    "]+",
    flags=re.UNICODE,
)
WHITESPACE_RE = re.compile(r"\s+")


class SanitizeError(ValueError):
    """Raised when sanitization leaves no usable reviews."""


def _parse_reviewed_at(value: str | date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = date_parser.parse(text).date()
    except (ValueError, OverflowError, TypeError):
        return None
    return parsed


def redact_text(value: str) -> str:
    """Replace sensitive identifiers with a stable redaction marker."""

    if not value:
        return ""

    redacted = value
    for pattern in (
        URL_WITH_PERSONAL_QUERY_RE,
        EMAIL_RE,
        UPI_RE,
        PHONE_RE,
        PAN_RE,
        CARD_OR_ACCOUNT_RE,
    ):
        redacted = pattern.sub(REDACTION_MARKER, redacted)
    return WHITESPACE_RE.sub(" ", redacted).strip()


def remove_emojis(value: str) -> str:
    """Strip emoji characters from review text."""

    if not value:
        return ""
    cleaned = EMOJI_RE.sub(" ", value)
    return WHITESPACE_RE.sub(" ", cleaned).strip()


def _word_count(title: str, text: str) -> int:
    combined = f"{title} {text}".strip()
    if not combined:
        return 0
    return len(combined.split())


def _is_english(title: str, text: str) -> bool:
    combined = f"{title} {text}".strip()
    if not combined:
        return False
    # Fast path for Play Store English copy — skip langdetect when Latin-heavy.
    letters = [ch for ch in combined if ch.isalpha()]
    if len(letters) >= 16:
        ascii_letters = sum(1 for ch in letters if "a" <= ch.lower() <= "z")
        if ascii_letters / len(letters) >= 0.92:
            return True
    try:
        return detect(combined) == "en"
    except LangDetectException:
        return False


def _clean_fields(title: str, text: str) -> tuple[str, str]:
    cleaned_title = remove_emojis(redact_text(title))
    cleaned_text = remove_emojis(redact_text(text))
    return cleaned_title, cleaned_text


def sanitize_reviews(raw_reviews: list[RawReview]) -> list[SanitizedReview]:
    """Sanitize raw reviews for later analysis stages.

    Identity fields in ``source_fields`` are dropped. Title and text are
    redacted and emoji-stripped. Reviews with fewer than 8 words or that are
    not English are discarded. No processed files are written.
    """

    sanitized: list[SanitizedReview] = []
    for review in raw_reviews:
        title, text = _clean_fields(review.title, review.text)
        if _word_count(title, text) < MIN_REVIEW_WORDS:
            continue
        if not _is_english(title, text):
            continue

        sanitized.append(
            SanitizedReview(
                run_id=str(uuid.uuid4()),
                rating=review.rating,
                title=title,
                text=text,
                reviewed_at=_parse_reviewed_at(review.reviewed_at),
            )
        )

    if not sanitized:
        raise SanitizeError("No usable reviews remain after sanitization")

    return sanitized
