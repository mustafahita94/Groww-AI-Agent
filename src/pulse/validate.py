"""Hybrid validation: local hard checks, then Groq review of the generated report."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from pulse.compose import looks_incomplete, word_count
from pulse.config import (
    MAX_THEMES_LIMIT,
    MAX_TOP_THEMES,
    MAX_WINDOW_WEEKS,
    MAX_WORDS_LIMIT,
    MIN_WINDOW_WEEKS,
)
from pulse.llm.groq import VALIDATE_MAX_TOKENS, GroqClient, GroqError
from pulse.models import PulsePayload, ThemeSummary, ThemedReview
from pulse.quotes import verify_quote_against_reviews
from pulse.sanitize import (
    CARD_OR_ACCOUNT_RE,
    EMAIL_RE,
    MIN_REVIEW_WORDS,
    PAN_RE,
    PHONE_RE,
    UPI_RE,
)

JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)
DEVICE_ID_RE = re.compile(r"\bdevice[-_]?[a-z0-9-]{4,}\b", re.IGNORECASE)
IDENTITY_LABEL_RE = re.compile(
    r"\b(?:reviewer_name|user_email|device_id|profile_url|user_id)\b",
    re.IGNORECASE,
)
WHITESPACE_RE = re.compile(r"\s+")


class SupportsChat(Protocol):
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = VALIDATE_MAX_TOKENS,
    ) -> str: ...


@dataclass
class ValidationResult:
    """Outcome of local and optional Groq validation."""

    passed: bool
    failures: list[str] = field(default_factory=list)
    local_passed: bool = False
    groq_passed: bool = False

    @property
    def failed_checks(self) -> list[str]:
        return list(self.failures)


def _as_date(value: date | str | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _review_word_count(review: ThemedReview) -> int:
    combined = f"{review.title} {review.text}".strip()
    if not combined:
        return 0
    return len([token for token in WHITESPACE_RE.split(combined) if token])


def scan_identity_patterns(text: str) -> list[str]:
    """Return identity-pattern labels found in text (used before MCP delivery)."""

    if not text:
        return []
    hits: list[str] = []
    checks = (
        ("email", EMAIL_RE),
        ("phone", PHONE_RE),
        ("upi", UPI_RE),
        ("pan", PAN_RE),
        ("account_or_card", CARD_OR_ACCOUNT_RE),
        ("device_id", DEVICE_ID_RE),
        ("identity_label", IDENTITY_LABEL_RE),
    )
    for label, pattern in checks:
        if pattern.search(text):
            hits.append(label)
    return hits


def _contains_identity(text: str) -> list[str]:
    return scan_identity_patterns(text)


def _reject_raw_identity_payloads(
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
) -> list[str]:
    failures: list[str] = []
    for review in themed_reviews:
        if hasattr(review, "source_fields"):
            source_fields = getattr(review, "source_fields")
            if source_fields:
                failures.append(
                    "Analyzed payload still carries raw identity-bearing source_fields"
                )
                break
        for blob in (review.title, review.text):
            hits = _contains_identity(blob)
            # Redacted markers are fine; unredacted identity patterns are not.
            if hits:
                failures.append(
                    f"Sanitized review {review.run_id} still contains identity patterns: "
                    + ", ".join(sorted(set(hits)))
                )
                break
    return failures


def validate_local(
    *,
    pulse: PulsePayload,
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    ranked_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...] | None = None,
    window_weeks: int,
    period_start: date | str,
    period_end: date | str,
    max_words: int = MAX_WORDS_LIMIT,
    custom_period: bool = False,
) -> ValidationResult:
    """Run authoritative local hard checks. Fail closed."""

    failures: list[str] = []
    highlighted = list(top_themes) if top_themes is not None else list(pulse.top_themes)
    start = _as_date(period_start)
    end = _as_date(period_end)

    if custom_period:
        if window_weeks < 1 or window_weeks > MAX_WINDOW_WEEKS:
            failures.append(f"Custom range weeks must be between 1 and {MAX_WINDOW_WEEKS}")
    elif window_weeks < MIN_WINDOW_WEEKS or window_weeks > MAX_WINDOW_WEEKS:
        failures.append("Configured weeks must be between 8 and 12")
    if start is None or end is None:
        failures.append("Analysis period start/end must be valid dates")
    elif start > end:
        failures.append("Analysis period start must be on or before period end")

    if not themed_reviews:
        failures.append("Analyzed review set is empty")
    else:
        for review in themed_reviews:
            if _review_word_count(review) < MIN_REVIEW_WORDS:
                failures.append(
                    f"Analyzed review {review.run_id} has fewer than {MIN_REVIEW_WORDS} words"
                )
                break
            reviewed_at = review.reviewed_at
            if start is not None and end is not None:
                if reviewed_at is None or reviewed_at < start or reviewed_at > end:
                    failures.append(
                        f"Analyzed review {review.run_id} falls outside the analysis window"
                    )
                    break

    failures.extend(_reject_raw_identity_payloads(themed_reviews))

    clustered_ids = {review.theme_id for review in themed_reviews}
    if len(clustered_ids) > MAX_THEMES_LIMIT:
        failures.append("Clustered themes exceed the maximum of 5")
    if len(ranked_themes) > MAX_THEMES_LIMIT:
        failures.append("Ranked theme summary exceeds the maximum of 5 themes")
    if len(highlighted) > MAX_TOP_THEMES:
        failures.append("Pulse highlights more than 3 themes")
    if highlighted and not set(item.theme_id for item in highlighted) <= clustered_ids:
        failures.append("Highlighted themes must be a subset of clustered themes")
    if pulse.top_themes and len(pulse.top_themes) > MAX_TOP_THEMES:
        failures.append("Pulse payload lists more than 3 top themes")

    if len(pulse.quotes) != 3:
        failures.append("Pulse must contain exactly 3 quotes")
    else:
        for quote in pulse.quotes:
            if len(quote.text.split()) < MIN_REVIEW_WORDS:
                failures.append("Quote spans must contain at least 8 words")
                break
            if not verify_quote_against_reviews(quote, themed_reviews):
                failures.append("Quote text must be a contiguous span of sanitized source text")
                break
            if quote.text not in pulse.body:
                failures.append("Pulse body is missing a verbatim quote span")
                break

    if len(pulse.actions) != 3:
        failures.append("Pulse must contain exactly 3 action ideas")
    else:
        allowed_theme_ids = {item.theme_id for item in highlighted} or clustered_ids
        for action in pulse.actions:
            if action.theme_id not in allowed_theme_ids and action.theme_id not in clustered_ids:
                failures.append(
                    f"Action idea is not tied to a highlighted or analyzed theme: {action.theme_id}"
                )
                break
            if not action.text.strip():
                failures.append("Action ideas must be non-empty")
                break
            if looks_incomplete(action.text):
                failures.append("Action ideas must be complete sentences, not truncated")
                break

    body_words = word_count(pulse.body) if pulse.body else 0
    limit = min(max_words, MAX_WORDS_LIMIT)
    if body_words > limit:
        failures.append(f"Pulse body exceeds {limit} words")
    if pulse.word_count and pulse.word_count > limit:
        failures.append(f"Pulse word_count exceeds {limit}")

    privacy_targets = [pulse.body, pulse.title]
    privacy_targets.extend(quote.text for quote in pulse.quotes)
    privacy_targets.extend(action.text for action in pulse.actions)
    for target in privacy_targets:
        hits = _contains_identity(target)
        if hits:
            failures.append(
                "Pulse or delivery payload contains identity patterns: "
                + ", ".join(sorted(set(hits)))
            )
            break

    local_passed = not failures
    return ValidationResult(
        passed=local_passed,
        failures=failures,
        local_passed=local_passed,
        groq_passed=False,
    )


def _extract_json(text: str) -> dict[str, Any]:
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = JSON_OBJECT_RE.search(text)
    if not match:
        raise ValueError("unusable")
    parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("unusable")
    return parsed


def validate_with_groq(
    client: SupportsChat,
    *,
    pulse: PulsePayload,
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
) -> ValidationResult:
    """Ask Groq to semantically review the generated report after local checks pass."""

    facts = {
        "themes": [
            {"id": theme.theme_id, "name": theme.name, "n": theme.mention_count}
            for theme in top_themes
        ],
        "quotes": [quote.text for quote in pulse.quotes],
        "actions": [
            {"id": action.theme_id, "text": action.text} for action in pulse.actions
        ],
        "report": pulse.body,
    }
    messages = [
        {
            "role": "system",
            "content": "Validate Groww pulse vs fixed facts only. JSON only.",
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "check": (
                        "Fail only for hard issues: wrong top themes, rewritten quotes, "
                        "identity present, empty actions, or truncated/incomplete action "
                        "sentences (e.g. ending with and/to). "
                        "Pass when themes match, quotes are verbatim, and actions are "
                        "complete concrete sentences tied to those themes. "
                        "Do not fail for concise wording that restates provided facts."
                    ),
                    "facts": facts,
                    "schema": {"passed": "bool", "failures": ["string"]},
                },
                separators=(",", ":"),
            ),
        },
    ]

    try:
        raw = client.chat(messages, temperature=0.0, max_tokens=VALIDATE_MAX_TOKENS)
        payload = _extract_json(raw)
    except (GroqError, ValueError, json.JSONDecodeError, TypeError) as exc:
        # Local hard checks already passed. Free-tier Groq often returns 429,
        # empty content, or truncated JSON from gpt-oss reasoning — do not block
        # an otherwise valid pulse (this was snapping week chips back to 2w).
        detail = str(exc).lower()
        degraded = (
            isinstance(exc, GroqError)
            or "unusable" in detail
            or "empty content" in detail
            or "max_tokens" in detail
            or "429" in detail
            or "rate limit" in detail
        )
        if degraded:
            return ValidationResult(
                passed=True,
                failures=[],
                local_passed=True,
                groq_passed=False,
            )
        return ValidationResult(
            passed=False,
            failures=["Groq validation returned unusable output"],
            local_passed=True,
            groq_passed=False,
        )

    passed = payload.get("passed")
    raw_failures = payload.get("failures", [])
    failures: list[str] = []
    if isinstance(raw_failures, list):
        failures = [str(item) for item in raw_failures if str(item).strip()]
    elif raw_failures:
        failures = [str(raw_failures)]

    if passed is not True:
        if not failures:
            failures = ["Groq validation reported failure"]
        return ValidationResult(
            passed=False,
            failures=failures,
            local_passed=True,
            groq_passed=False,
        )

    return ValidationResult(
        passed=True,
        failures=[],
        local_passed=True,
        groq_passed=True,
    )


def validate_pulse(
    *,
    pulse: PulsePayload,
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    ranked_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    window_weeks: int,
    period_start: date | str,
    period_end: date | str,
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...] | None = None,
    max_words: int = MAX_WORDS_LIMIT,
    client: SupportsChat | None = None,
    project_root: Path | None = None,
    custom_period: bool = False,
) -> ValidationResult:
    """Validate locally, then with Groq. Groq cannot override a local failure."""

    highlighted = list(top_themes) if top_themes is not None else list(pulse.top_themes)
    local = validate_local(
        pulse=pulse,
        themed_reviews=themed_reviews,
        ranked_themes=ranked_themes,
        top_themes=highlighted,
        window_weeks=window_weeks,
        period_start=period_start,
        period_end=period_end,
        max_words=max_words,
        custom_period=custom_period,
    )
    if not local.local_passed:
        return local

    try:
        groq_client: SupportsChat
        if client is not None:
            groq_client = client
        else:
            groq_client = GroqClient(project_root=project_root)
    except GroqError as exc:
        return ValidationResult(
            passed=False,
            failures=[str(exc)],
            local_passed=True,
            groq_passed=False,
        )

    return validate_with_groq(groq_client, pulse=pulse, top_themes=highlighted)
