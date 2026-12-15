"""Compose the weekly review pulse report with Groq after local quote selection."""

from __future__ import annotations

import re
from datetime import date
from typing import Protocol

from pulse.actions import (
    ActionError,
    generate_insights_and_actions,
    recurring_phrases,
)
from pulse.config import ThemeConfig
from pulse.llm.groq import INSIGHTS_MAX_TOKENS
from pulse.models import ActionIdea, PulsePayload, Quote, ThemeSummary, ThemedReview

WHITESPACE_RE = re.compile(r"\s+")

PULSE_TITLE = "Groww Weekly Review Pulse"

# Mid-clip leftovers that make scannable copy look truncated ("… and.", "… to.").
_DANGLING_TAILS = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "to",
        "for",
        "of",
        "in",
        "on",
        "at",
        "by",
        "with",
        "from",
        "into",
        "onto",
        "as",
        "vs",
        "via",
        "than",
        "then",
        "that",
        "which",
        "who",
        "whom",
        "whose",
        "aiming",
        "trying",
        "including",
        "using",
        "about",
        "toward",
        "towards",
        "while",
        "when",
        "where",
        "because",
        "so",
        "such",
    }
)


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


def looks_incomplete(text: str) -> bool:
    """True when a line looks cut off mid-phrase (fails scannable/concrete checks)."""

    cleaned = text.strip()
    if not cleaned:
        return True
    tokens = [token for token in WHITESPACE_RE.split(cleaned) if token]
    if len(tokens) < 4:
        return True
    last = tokens[-1].rstrip(".,;:!?\"'").lower()
    if last in _DANGLING_TAILS:
        return True
    if cleaned.endswith((",", ";", ":", "-", "—", "–")):
        return True
    # Truncation mid-parenthetical / percent label (e.g. "(41%.").
    if cleaned.count("(") != cleaned.count(")"):
        return True
    if cleaned.endswith(("%.", "%")) and "(" in cleaned and cleaned.rfind("(") > cleaned.rfind(")"):
        return True
    return False


def _shorten_sentence(text: str, max_words: int) -> str:
    """Clip to max_words without leaving dangling connectors like 'and.' / 'to.'."""

    tokens = [token for token in WHITESPACE_RE.split(text.strip()) if token]
    if len(tokens) <= max_words:
        return text.strip()

    window = tokens[:max_words]
    for index in range(len(window) - 1, 2, -1):
        if window[index].endswith((".", "!", "?")):
            return " ".join(window[: index + 1]).strip()

    while len(window) > 3 and window[-1].rstrip(".,;:!?\"'").lower() in _DANGLING_TAILS:
        window.pop()

    clipped = " ".join(window).rstrip(".,;:")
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


def _share_label(share: float) -> str:
    return f"{share * 100:.0f}%"


def _fallback_insight(
    theme: ThemeSummary,
    phrases: list[str] | None = None,
) -> str:
    """Metric-backed theme description with enough detail for the dashboard."""

    neg_pct = round(
        100.0 * theme.negative_review_count / max(theme.mention_count, 1)
    )
    if phrases:
        focus = ", ".join(phrases[:2])
        cite = f'users repeatedly cite "{focus}"'
    else:
        cite = "users report recurring friction"
    recent = (
        f" {theme.recent_week_count} landed in the latest week."
        if theme.recent_week_count > 0
        else ""
    )
    return (
        f"{theme.negative_review_count}/{theme.mention_count} mentions are "
        f"negative ({neg_pct}%, {theme.average_rating:.1f}★, "
        f"{_share_label(theme.share)} share); {cite}.{recent}"
    )


def _fallback_action(
    theme: ThemeSummary,
    phrases: list[str] | None = None,
) -> ActionIdea:
    """Concrete next step grounded in volume, rating, and recurring phrases."""

    focus = phrases[0] if phrases else "top failure modes"
    owner = "Support" if theme.average_rating < 2.5 else "Product"
    return ActionIdea(
        theme_id=theme.theme_id,
        theme_name=theme.name,
        text=(
            f"{owner}: review the {theme.negative_review_count} negative "
            f"{theme.name} cases tied to {focus} and ship a clearer status "
            f"or recovery path this sprint."
        ),
    )


def _phrase_map_for_themes(
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    themes: tuple[ThemeConfig, ...] | list[ThemeConfig] | None,
) -> dict[str, list[str]]:
    if not themes:
        return {theme.theme_id: [] for theme in top_themes}
    theme_by_id = {theme.id: theme for theme in themes}
    reviews_by_theme: dict[str, list[ThemedReview]] = {}
    for review in themed_reviews:
        reviews_by_theme.setdefault(review.theme_id, []).append(review)
    phrases: dict[str, list[str]] = {}
    for summary in top_themes:
        config = theme_by_id.get(summary.theme_id)
        if config is None:
            phrases[summary.theme_id] = []
            continue
        phrases[summary.theme_id] = recurring_phrases(
            config,
            reviews_by_theme.get(summary.theme_id, []),
            limit=3,
        )
    return phrases


def _ensure_complete_copy(
    insights: dict[str, str],
    actions: list[ActionIdea],
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    phrases_by_theme: dict[str, list[str]] | None = None,
) -> tuple[dict[str, str], list[ActionIdea]]:
    """Replace cut-off Groq/local copy with concrete metric-backed fallbacks."""

    phrase_map = phrases_by_theme or {}
    theme_by_id = {theme.theme_id: theme for theme in top_themes}
    fixed_insights = dict(insights)
    for theme in top_themes:
        insight = fixed_insights.get(theme.theme_id, "")
        if looks_incomplete(insight):
            fixed_insights[theme.theme_id] = _fallback_insight(
                theme,
                phrase_map.get(theme.theme_id),
            )

    fixed_actions: list[ActionIdea] = []
    for action in actions:
        theme = theme_by_id.get(action.theme_id)
        if theme is None or looks_incomplete(action.text):
            fixed_actions.append(
                _fallback_action(theme, phrase_map.get(theme.theme_id))
                if theme is not None
                else action
            )
        else:
            fixed_actions.append(action)
    return fixed_insights, fixed_actions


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
    """Locally shorten copy while keeping quotes verbatim and actions complete."""

    trimmed_insights = dict(insights)
    trimmed_actions = [
        ActionIdea(theme_id=action.theme_id, theme_name=action.theme_name, text=action.text)
        for action in actions
    ]

    def _render(
        next_insights: dict[str, str],
        next_actions: list[ActionIdea],
    ) -> str:
        return render_pulse_body(
            period_start=period_start,
            period_end=period_end,
            review_count=review_count,
            average_rating=average_rating,
            top_themes=top_themes,
            insights=next_insights,
            quotes=quotes,
            actions=next_actions,
        )

    # Prefer shrinking insights first so actions stay concrete.
    for insight_words in (28, 22, 16, 12):
        for theme_id, insight in list(trimmed_insights.items()):
            candidate = _shorten_sentence(insight, insight_words)
            trimmed_insights[theme_id] = (
                candidate if not looks_incomplete(candidate) else insight
            )
        body = _render(trimmed_insights, trimmed_actions)
        if word_count(body) <= max_words:
            return body, trimmed_insights, trimmed_actions

    for action_words in (28, 22, 18):
        next_actions: list[ActionIdea] = []
        for action in trimmed_actions:
            candidate = _shorten_sentence(action.text, action_words)
            if looks_incomplete(candidate):
                theme = next(
                    (item for item in top_themes if item.theme_id == action.theme_id),
                    None,
                )
                next_actions.append(
                    _fallback_action(theme) if theme is not None else action
                )
            else:
                next_actions.append(
                    ActionIdea(
                        theme_id=action.theme_id,
                        theme_name=action.theme_name,
                        text=candidate,
                    )
                )
        trimmed_actions = next_actions
        body = _render(trimmed_insights, trimmed_actions)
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


def compose_pulse_local(
    *,
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    quotes: list[Quote] | tuple[Quote, ...],
    period_start: date | str,
    period_end: date | str,
    max_words: int = 250,
    review_count: int | None = None,
    average_rating: float | None = None,
    themes: tuple[ThemeConfig, ...] | list[ThemeConfig] | None = None,
) -> PulsePayload:
    """Build a valid pulse from local theme metrics — no Groq round-trip.

    Used for UI week-chip switches (2w→4w) so themes/quotes appear in seconds.
    """

    if not top_themes:
        raise ComposeError("Missing top-theme evidence for report generation")
    if len(quotes) != 3:
        raise ComposeError("Report generation requires exactly 3 quotes")
    if max_words > 250:
        raise ComposeError("max_words must be at most 250")

    analyzed_count = review_count if review_count is not None else len(themed_reviews)
    avg = average_rating if average_rating is not None else _average_rating(themed_reviews)
    phrase_map = _phrase_map_for_themes(top_themes, themed_reviews, themes)
    insights = {
        theme.theme_id: _fallback_insight(theme, phrase_map.get(theme.theme_id))
        for theme in top_themes
    }
    actions = [
        _fallback_action(theme, phrase_map.get(theme.theme_id)) for theme in top_themes
    ]
    insights, actions = _ensure_complete_copy(
        insights, actions, top_themes, phrase_map
    )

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
        insights, actions = _ensure_complete_copy(
            insights, actions, top_themes, phrase_map
        )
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
        raise ComposeError(
            "Unable to fit the weekly report within 250 words without changing quote wording"
        )
    if not _quotes_present_verbatim(body, quotes):
        raise ComposeError("Generated report altered verbatim quotes")

    return PulsePayload(
        title=PULSE_TITLE,
        period_start=period_start,
        period_end=period_end,
        review_count=analyzed_count,
        average_rating=avg,
        top_themes=list(top_themes),
        quotes=list(quotes),
        actions=list(actions),
        insights=dict(insights),
        body=body,
        word_count=word_count(body),
    )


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
    skip_llm: bool = False,
) -> PulsePayload:
    """Generate the weekly report with Groq while keeping quotes verbatim."""

    if skip_llm:
        return compose_pulse_local(
            themed_reviews=themed_reviews,
            top_themes=top_themes,
            quotes=quotes,
            period_start=period_start,
            period_end=period_end,
            max_words=max_words,
            review_count=review_count,
            average_rating=average_rating,
            themes=themes,
        )

    if not top_themes:
        raise ComposeError("Missing top-theme evidence for report generation")
    if len(quotes) != 3:
        raise ComposeError("Report generation requires exactly 3 quotes")
    if max_words > 250:
        raise ComposeError("max_words must be at most 250")

    analyzed_count = review_count if review_count is not None else len(themed_reviews)
    avg = average_rating if average_rating is not None else _average_rating(themed_reviews)
    phrase_map = _phrase_map_for_themes(top_themes, themed_reviews, themes)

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

    insights, actions = _ensure_complete_copy(
        insights, actions, top_themes, phrase_map
    )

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
        insights, actions = _ensure_complete_copy(
            insights, actions, top_themes, phrase_map
        )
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
            # Fallbacks can re-inflate slightly; one more insight-only pass.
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
            insights, actions = _ensure_complete_copy(
                insights, actions, top_themes, phrase_map
            )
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
        raise ComposeError(
            "Unable to fit the weekly report within 250 words without changing quote wording"
        )
    if any(looks_incomplete(action.text) for action in actions):
        raise ComposeError("Generated actions are incomplete or truncated")
    if any(looks_incomplete(insights[theme.theme_id]) for theme in top_themes):
        raise ComposeError("Generated insights are incomplete or truncated")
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
        insights=dict(insights),
        body=body,
        word_count=word_count(body),
    )
