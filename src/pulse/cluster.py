"""Assign cleaned reviews to at most five Groww themes via lexicon scoring."""

from __future__ import annotations

import re
from dataclasses import dataclass

from pulse.config import MAX_THEMES_LIMIT, ThemeConfig
from pulse.models import SanitizedReview, ThemedReview
from pulse.sanitize import REDACTION_MARKER

MIN_MATCH_THRESHOLD = 1.0
MULTI_WORD_WEIGHT = 2.0
SINGLE_WORD_WEIGHT = 1.0
WHITESPACE_RE = re.compile(r"\s+")
TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?|&")


class ClusterError(ValueError):
    """Raised when theme clustering cannot assign reviews safely."""


@dataclass(frozen=True)
class _ThemeScore:
    theme: ThemeConfig
    score: float
    multi_word_hits: int
    token_overlap: int


def _validate_themes(themes: tuple[ThemeConfig, ...] | list[ThemeConfig]) -> tuple[ThemeConfig, ...]:
    theme_list = tuple(themes)
    if not theme_list:
        raise ClusterError("theme configuration must define at least one theme")
    if len(theme_list) > MAX_THEMES_LIMIT:
        raise ClusterError("theme configuration must define at most 5 themes")
    return theme_list


def build_matching_text(title: str, text: str) -> str:
    """Build lowercase matching text from cleaned title and body.

    Redaction markers are removed so they never contribute theme signal.
    """

    combined = f"{title} {text}".lower()
    combined = combined.replace(REDACTION_MARKER.lower(), " ")
    return WHITESPACE_RE.sub(" ", combined).strip()


def _contains_phrase(haystack: str, phrase: str) -> bool:
    pattern = r"(?<!\w)" + re.escape(phrase.lower()) + r"(?!\w)"
    return re.search(pattern, haystack) is not None


def _tokens(value: str) -> set[str]:
    return {token for token in TOKEN_RE.findall(value.lower()) if token}


def _lexicon_tokens(theme: ThemeConfig) -> set[str]:
    tokens: set[str] = set()
    for phrase in theme.match_phrases:
        tokens.update(_tokens(phrase))
    return tokens


def _score_theme(matching_text: str, theme: ThemeConfig) -> _ThemeScore:
    score = 0.0
    multi_word_hits = 0
    for phrase in theme.match_phrases:
        if not _contains_phrase(matching_text, phrase):
            continue
        word_count = len(phrase.split())
        if word_count > 1:
            score += MULTI_WORD_WEIGHT
            multi_word_hits += 1
        else:
            score += SINGLE_WORD_WEIGHT

    overlap = len(_tokens(matching_text) & _lexicon_tokens(theme))
    return _ThemeScore(
        theme=theme,
        score=score,
        multi_word_hits=multi_word_hits,
        token_overlap=overlap,
    )


def _pick_theme(scores: list[_ThemeScore]) -> _ThemeScore:
    above = [item for item in scores if item.score >= MIN_MATCH_THRESHOLD]
    if above:
        return min(
            above,
            key=lambda item: (
                -item.score,
                -item.multi_word_hits,
                item.theme.order,
                item.theme.id,
            ),
        )

    return min(
        scores,
        key=lambda item: (
            -item.token_overlap,
            item.theme.order,
            item.theme.id,
        ),
    )


def assign_themes(
    reviews: list[SanitizedReview] | tuple[SanitizedReview, ...],
    themes: tuple[ThemeConfig, ...] | list[ThemeConfig],
) -> list[ThemedReview]:
    """Assign each cleaned review exactly one of at most five theme ids.

    Uses deterministic lexicon phrase scoring. No LLM or embedding calls.
    """

    theme_list = _validate_themes(themes)
    themed: list[ThemedReview] = []

    for review in reviews:
        matching_text = build_matching_text(review.title, review.text)
        scores = [_score_theme(matching_text, theme) for theme in theme_list]
        chosen = _pick_theme(scores)
        themed.append(
            ThemedReview(
                run_id=review.run_id,
                rating=review.rating,
                title=review.title,
                text=review.text,
                reviewed_at=review.reviewed_at,
                theme_id=chosen.theme.id,
                match_score=float(chosen.score if chosen.score >= MIN_MATCH_THRESHOLD else chosen.token_overlap),
            )
        )

    theme_ids = {review.theme_id for review in themed}
    if len(theme_ids) > MAX_THEMES_LIMIT:
        raise ClusterError("clustered result contains more than 5 themes")

    return themed
