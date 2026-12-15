"""Compose the weekly review pulse report with Groq after local quote selection."""

from __future__ import annotations

import re
from datetime import date
from typing import Protocol

from pulse.actions import ActionError, generate_insights_and_actions
from pulse.config import ThemeConfig
from pulse.llm.groq import INSIGHTS_MAX_TOKENS
from pulse.models import ActionIdea, PulsePayload, Quote, ThemeSummary, ThemedReview

WHITESPACE_RE = re.compile(r"\s+")

PULSE_TITLE = "Groww Weekly Review Pulse"


class SupportsChat(Protocol):
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = INSIGHTS_MAX_TOKENS,
    ) -> str: ...


class ComposeError(ValueError):
    """Raised when the weekly report cannot be composed within constraints."""


def word_count(text: str) -> int:
    return len([token for token in WHITESPACE_RE.split(text.strip()) if token])


def _format_period(value: date | str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _share_pct(share: float) -> str:
    return f"{share * 100:.0f}%"


def _rating_label(rating: int | float | None) -> str:
    if rating is None:
        return "n/a"
    if float(rating).is_integer():
        return str(int(rating))
    return f"{float(rating):.1f}"


def _shorten_sentence(text: str, max_words: int) -> str:
    tokens = [token for token in WHITESPACE_RE.split(text.strip()) if token]
    if len(tokens) <= max_words:
        return text.strip()
    clipped = " ".join(tokens[:max_words]).rstrip(".,;:")
    return clipped + "."


def render_pulse_body(
    *,
    period_start: date | str,
    period_end: date | str,
    review_count: int,
    average_rating: float,
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    insights: dict[str, str],
    quotes: list[Quote] | tuple[Quote, ...],
    actions: list[ActionIdea] | tuple[ActionIdea, ...],
) -> str:
    """Render the scannable weekly pulse in the required section order."""

    lines = [
        PULSE_TITLE,
        f"Period: {_format_period(period_start)} to {_format_period(period_end)}",
        f"Reviews analyzed: {review_count}",
        f"Average rating: {average_rating:.1f}",
        "",
        "Top themes",
    ]
    for index, theme in enumerate(top_themes, start=1):
        insight = insights.get(theme.theme_id, "").strip()
        if not insight:
            raise ComposeError(f"Missing insight for theme {theme.theme_id}")
        lines.append(
            f"{index}. {theme.name} — {theme.mention_count} reviews "
            f"({_share_pct(theme.share)}). {insight}"
        )

    lines.extend(["", "What users said"])
    for quote in quotes:
        lines.append(f'- "{quote.text}" ({_rating_label(quote.rating)} stars)')

    lines.extend(["", "Next actions"])
    for index, action in enumerate(actions, start=1):
        text = action.text.strip()
        if not text.lower().startswith(action.theme_name.lower()):
            text = f"{action.theme_name}: {text}"
        lines.append(f"{index}. {text}")

    return "\n".join(lines).strip() + "\n"


def _trim_for_limit(
    body: str,
    insights: dict[str, str],
    actions: list[ActionIdea],
    *,
    max_words: int,
    period_start: date | str,
    period_end: date | str,
    review_count: int,
    average_rating: float,
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    quotes: list[Quote] | tuple[Quote, ...],
) -> tuple[str, dict[str, str], list[ActionIdea]]:
    """Locally shorten insights and actions while keeping quotes verbatim."""

    trimmed_insights = dict(insights)
    trimmed_actions = [
        ActionIdea(theme_id=action.theme_id, theme_name=action.theme_name, text=action.text)
        for action in actions
    ]

    for insight_words, action_words in ((18, 22), (12, 16), (8, 12)):
        for theme_id, insight in list(trimmed_insights.items()):
            trimmed_insights[theme_id] = _shorten_sentence(insight, insight_words)
        trimmed_actions = [
            ActionIdea(
                theme_id=action.theme_id,
                theme_name=action.theme_name,
                text=_shorten_sentence(action.text, action_words),
            )
            for action in trimmed_actions
        ]
        body = render_pulse_body(
            period_start=period_start,
            period_end=period_end,
            review_count=review_count,
            average_rating=average_rating,
            top_themes=top_themes,
            insights=trimmed_insights,
            quotes=quotes,
            actions=trimmed_actions,
        )
        if word_count(body) <= max_words:
            return body, trimmed_insights, trimmed_actions

    return body, trimmed_insights, trimmed_actions


def _quotes_present_verbatim(body: str, quotes: list[Quote] | tuple[Quote, ...]) -> bool:
    return all(quote.text in body for quote in quotes)


def _average_rating(reviews: list[ThemedReview] | tuple[ThemedReview, ...]) -> float:
    ratings = [float(review.rating) for review in reviews if review.rating is not None]
    if not ratings:
        return 0.0
    return sum(ratings) / len(ratings)


def compose_pulse(
    *,
    client: SupportsChat,
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    themes: tuple[ThemeConfig, ...] | list[ThemeConfig],
    quotes: list[Quote] | tuple[Quote, ...],
    period_start: date | str,
    period_end: date | str,
    max_words: int = 250,
    action_count: int = 3,
    review_count: int | None = None,
    average_rating: float | None = None,
) -> PulsePayload:
    """Generate the weekly report with Groq while keeping quotes verbatim."""

    if not top_themes:
        raise ComposeError("Missing top-theme evidence for report generation")
    if len(quotes) != 3:
        raise ComposeError("Report generation requires exactly 3 quotes")
    if max_words > 250:
        raise ComposeError("max_words must be at most 250")

    analyzed_count = review_count if review_count is not None else len(themed_reviews)
    avg = average_rating if average_rating is not None else _average_rating(themed_reviews)

    try:
        insights, actions = generate_insights_and_actions(
            client,
            top_themes,
            themed_reviews,
            themes,
            action_count=action_count,
        )
    except ActionError as exc:
        raise ComposeError(str(exc)) from exc

    if len(actions) != 3:
        raise ComposeError("Report generation requires exactly 3 action ideas")

    # Preferred path: deterministic layout with Groq insights/actions so quotes
    # stay exact and section order is guaranteed.
    body = render_pulse_body(
        period_start=period_start,
        period_end=period_end,
        review_count=analyzed_count,
        average_rating=avg,
        top_themes=top_themes,
        insights=insights,
        quotes=quotes,
        actions=actions,
    )

    if word_count(body) > max_words:
        # Local trim only — avoids a third Groq call under TPM/TPD limits.
        body, insights, actions = _trim_for_limit(
            body,
            insights,
            actions,
            max_words=max_words,
            period_start=period_start,
            period_end=period_end,
            review_count=analyzed_count,
            average_rating=avg,
            top_themes=top_themes,
            quotes=quotes,
        )

    if word_count(body) > max_words:
        raise ComposeError(
            "Unable to fit the weekly report within 250 words without changing quote wording"
        )
    if not _quotes_present_verbatim(body, quotes):
        raise ComposeError("Generated report altered verbatim quotes")
    if PULSE_TITLE not in body:
        raise ComposeError("Generated report is missing the required title")

    for theme in top_themes:
        if theme.name not in body:
            raise ComposeError(f"Generated report is missing theme {theme.name}")

    return PulsePayload(
        title=PULSE_TITLE,
        period_start=period_start,
        period_end=period_end,
        review_count=analyzed_count,
        average_rating=avg,
        top_themes=list(top_themes),
        quotes=list(quotes),
        actions=list(actions),
        body=body,
        word_count=word_count(body),
    )
