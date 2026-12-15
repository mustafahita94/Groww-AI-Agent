"""Select verbatim anonymized quotes from cleaned, themed reviews."""

from __future__ import annotations

import re
from dataclasses import dataclass

from pulse.models import Quote, ThemeSummary, ThemedReview
from pulse.sanitize import MIN_REVIEW_WORDS, REDACTION_MARKER

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
WHITESPACE_RE = re.compile(r"\s+")


class QuoteError(ValueError):
    """Raised when usable verbatim quotes cannot be selected."""


@dataclass(frozen=True)
class _Candidate:
    text: str
    rating: int | float | None
    theme_id: str
    run_id: str
    source_field: str
    preference: tuple[int, float, int]


def _word_count(text: str) -> int:
    return len([token for token in WHITESPACE_RE.split(text.strip()) if token])


def _content_word_count(text: str) -> int:
    cleaned = text.replace(REDACTION_MARKER, " ")
    return _word_count(cleaned)


def _is_mostly_redacted(text: str) -> bool:
    words = [token for token in WHITESPACE_RE.split(text.strip()) if token]
    if not words:
        return True
    redacted = sum(1 for token in words if token == REDACTION_MARKER)
    return redacted / len(words) >= 0.5 or _content_word_count(text) < MIN_REVIEW_WORDS


def _normalize_whitespace(text: str) -> str:
    return WHITESPACE_RE.sub(" ", text).strip()


def _rating_preference(rating: int | float | None) -> float:
    if rating is None:
        return 3.5
    value = float(rating)
    if 1.0 <= value <= 3.0:
        return value
    return value + 10.0


def _length_preference(words: int) -> float:
    """Prefer informative mid-length quotes over tiny rants or essay-length spans."""

    if 14 <= words <= 36:
        return 0.0
    if 12 <= words <= 48:
        return 1.0
    if words < 12:
        return 4.0 + float(12 - words)
    return 2.0 + (words - 48) * 0.05


def _contiguous_in_source(span: str, source: str) -> bool:
    return span in source


def _sentence_spans(field_text: str, min_words: int) -> list[str]:
    normalized = _normalize_whitespace(field_text)
    if not normalized:
        return []

    sentences = [part.strip() for part in SENTENCE_SPLIT_RE.split(normalized) if part.strip()]
    if not sentences:
        sentences = [normalized]

    spans: list[str] = []
    for index, sentence in enumerate(sentences):
        if _word_count(sentence) >= min_words and not _is_mostly_redacted(sentence):
            spans.append(sentence)
        if index + 1 < len(sentences):
            pair = _normalize_whitespace(f"{sentence} {sentences[index + 1]}")
            if _word_count(pair) >= min_words and not _is_mostly_redacted(pair):
                spans.append(pair)

    if _word_count(normalized) >= min_words and not _is_mostly_redacted(normalized):
        spans.append(normalized)

    # Prefer informative mid-length spans, then shorter/longer fallbacks.
    unique: list[str] = []
    seen: set[str] = set()
    for span in sorted(
        spans,
        key=lambda item: (_length_preference(_word_count(item)), _word_count(item), len(item)),
    ):
        if span not in seen:
            seen.add(span)
            unique.append(span)
    return unique


def _candidates_for_review(review: ThemedReview, min_words: int) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    for field_name, field_text in (("title", review.title), ("text", review.text)):
        if not field_text or not field_text.strip():
            continue
        for span in _sentence_spans(field_text, min_words):
            if not _contiguous_in_source(span, field_text):
                continue
            words = _word_count(span)
            candidates.append(
                _Candidate(
                    text=span,
                    rating=review.rating,
                    theme_id=review.theme_id,
                    run_id=review.run_id,
                    source_field=field_name,
                    preference=(
                        0 if field_name == "text" else 1,
                        _rating_preference(review.rating),
                        _length_preference(words),
                    ),
                )
            )
    return candidates


def _best_candidate(
    candidates: list[_Candidate],
    used_run_ids: set[str],
    used_texts: set[str],
) -> _Candidate | None:
    available = [
        item
        for item in candidates
        if item.run_id not in used_run_ids and item.text not in used_texts
    ]
    if not available:
        return None
    return min(available, key=lambda item: item.preference)


def select_quotes(
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    quote_count: int = 3,
    min_words: int = MIN_REVIEW_WORDS,
) -> list[Quote]:
    """Select exactly `quote_count` verbatim spans from cleaned themed reviews.

    Prefers one quote per top theme. Never invents wording.
    """

    if quote_count < 1:
        raise QuoteError("quote_count must be at least 1")
    if not themed_reviews:
        raise QuoteError("No themed reviews available for quote selection")
    if not top_themes:
        raise QuoteError("No top themes available for quote selection")

    by_theme: dict[str, list[_Candidate]] = {}
    all_candidates: list[_Candidate] = []
    for review in themed_reviews:
        review_candidates = _candidates_for_review(review, min_words)
        if not review_candidates:
            continue
        by_theme.setdefault(review.theme_id, []).extend(review_candidates)
        all_candidates.extend(review_candidates)

    selected: list[Quote] = []
    used_run_ids: set[str] = set()
    used_texts: set[str] = set()

    for theme in top_themes:
        if len(selected) >= quote_count:
            break
        chosen = _best_candidate(by_theme.get(theme.theme_id, []), used_run_ids, used_texts)
        if chosen is None:
            continue
        selected.append(
            Quote(
                text=chosen.text,
                rating=chosen.rating,
                theme_id=chosen.theme_id,
                run_id=chosen.run_id,
                source_field=chosen.source_field,
            )
        )
        used_run_ids.add(chosen.run_id)
        used_texts.add(chosen.text)

    while len(selected) < quote_count:
        chosen = _best_candidate(all_candidates, used_run_ids, used_texts)
        if chosen is None:
            break
        selected.append(
            Quote(
                text=chosen.text,
                rating=chosen.rating,
                theme_id=chosen.theme_id,
                run_id=chosen.run_id,
                source_field=chosen.source_field,
            )
        )
        used_run_ids.add(chosen.run_id)
        used_texts.add(chosen.text)

    if len(selected) < quote_count:
        raise QuoteError(
            f"Fewer than {quote_count} usable quotes exist "
            f"(found {len(selected)})"
        )

    return selected[:quote_count]


def verify_quote_against_reviews(
    quote: Quote,
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
) -> bool:
    """Return True when the quote span still occurs in its sanitized source review."""

    for review in themed_reviews:
        if review.run_id != quote.run_id:
            continue
        source = review.title if quote.source_field == "title" else review.text
        return _contiguous_in_source(quote.text, source) and _word_count(quote.text) >= MIN_REVIEW_WORDS
    return False
