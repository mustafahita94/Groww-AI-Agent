"""Compose the weekly review pulse report with Groq after local quote selection."""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Protocol

from pulse.actions import ActionError, generate_insights_and_actions
from pulse.config import ThemeConfig
from pulse.models import ActionIdea, PulsePayload, Quote, ThemeSummary, ThemedReview

WHITESPACE_RE = re.compile(r"\s+")
JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)

PULSE_TITLE = "Groww Weekly Review Pulse"


class SupportsChat(Protocol):
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 900,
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


def _parse_report_json(text: str) -> dict[str, object]:
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = JSON_OBJECT_RE.search(text)
    if not match:
        raise ComposeError("Groq returned unusable report output")
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ComposeError("Groq returned unusable report output") from exc
    if not isinstance(parsed, dict):
        raise ComposeError("Groq returned unusable report output")
    return parsed


def _request_full_report(
    client: SupportsChat,
    *,
    period_start: date | str,
    period_end: date | str,
    review_count: int,
    average_rating: float,
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    quotes: list[Quote] | tuple[Quote, ...],
    insights: dict[str, str],
    actions: list[ActionIdea],
    max_words: int,
    shorten: bool = False,
) -> str:
    fixed_quotes = [
        {"text": quote.text, "rating": quote.rating, "theme_id": quote.theme_id}
        for quote in quotes
    ]
    theme_rows = [
        {
            "theme_id": theme.theme_id,
            "name": theme.name,
            "mention_count": theme.mention_count,
            "share": round(theme.share, 4),
            "insight": insights[theme.theme_id],
        }
        for theme in top_themes
    ]
    action_rows = [
        {"theme_id": action.theme_id, "theme_name": action.theme_name, "text": action.text}
        for action in actions
    ]

    instruction = (
        "Write the full Groww Weekly Review Pulse body using only the fixed facts. "
        "Keep quotes exactly as provided. Do not rewrite quote text. "
        f"Stay at or under {max_words} words."
    )
    if shorten:
        instruction = (
            "The previous draft was too long. Rewrite a shorter version under "
            f"{max_words} words. Keep the same section order and keep every quote "
            "verbatim. Shorten only insights and actions."
        )

    user = {
        "instruction": instruction,
        "required_title": PULSE_TITLE,
        "fixed_facts": {
            "period_start": _format_period(period_start),
            "period_end": _format_period(period_end),
            "review_count": review_count,
            "average_rating": round(average_rating, 2),
        },
        "top_themes": theme_rows,
        "quotes": fixed_quotes,
        "actions": action_rows,
        "layout": [
            "Groww Weekly Review Pulse",
            "Period: <start> to <end>",
            "Reviews analyzed: <n>",
            "Average rating: <x.x>",
            "Top themes",
            "What users said",
            "Next actions",
        ],
        "response_schema": {"body": "full report text"},
    }

    raw = client.chat(
        [
            {
                "role": "system",
                "content": (
                    "You generate a scannable weekly product pulse. Use fixed facts "
                    "exactly. Never invent quotes or reviewer identity. Return JSON only."
                ),
            },
            {"role": "user", "content": json.dumps(user)},
        ],
        temperature=0.2,
        max_tokens=900,
    )
    payload = _parse_report_json(raw)
    body = payload.get("body")
    if not isinstance(body, str) or not body.strip():
        raise ComposeError("Groq returned unusable report output")
    return body.strip() + ("\n" if not body.endswith("\n") else "")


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
        # Ask Groq for a shorter full report, then fall back to local trimming.
        try:
            llm_body = _request_full_report(
                client,
                period_start=period_start,
                period_end=period_end,
                review_count=analyzed_count,
                average_rating=avg,
                top_themes=top_themes,
                quotes=quotes,
                insights=insights,
                actions=actions,
                max_words=max_words,
                shorten=True,
            )
            if (
                _quotes_present_verbatim(llm_body, quotes)
                and PULSE_TITLE in llm_body
                and word_count(llm_body) <= max_words
            ):
                body = llm_body
            else:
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
        except ComposeError:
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
