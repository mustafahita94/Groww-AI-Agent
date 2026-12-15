"""Groq-backed theme insights and concrete action ideas."""

from __future__ import annotations

import json
import re
from typing import Protocol

from pulse.config import ThemeConfig
from pulse.models import ActionIdea, ThemeSummary, ThemedReview

JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


class SupportsChat(Protocol):
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 900,
    ) -> str: ...


class ActionError(ValueError):
    """Raised when Groq cannot produce usable insights or actions."""


def _recurring_phrases(
    theme: ThemeConfig,
    reviews: list[ThemedReview],
    limit: int = 5,
) -> list[str]:
    blob = " ".join(f"{review.title} {review.text}" for review in reviews).lower()
    hits: list[tuple[int, str]] = []
    for phrase in theme.match_phrases:
        needle = phrase.lower()
        count = blob.count(needle)
        if count > 0:
            hits.append((count, phrase))
    hits.sort(key=lambda item: (-item[0], item[1]))
    return [phrase for _, phrase in hits[:limit]]


def build_theme_evidence(
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    themes: tuple[ThemeConfig, ...] | list[ThemeConfig],
) -> list[dict[str, object]]:
    """Build sanitized theme evidence for Groq (no reviewer identity)."""

    if not top_themes:
        raise ActionError("Missing top-theme evidence for action generation")

    theme_by_id = {theme.id: theme for theme in themes}
    reviews_by_theme: dict[str, list[ThemedReview]] = {}
    for review in themed_reviews:
        reviews_by_theme.setdefault(review.theme_id, []).append(review)

    evidence: list[dict[str, object]] = []
    for summary in top_themes:
        theme = theme_by_id.get(summary.theme_id)
        if theme is None:
            raise ActionError(f"Missing theme configuration for {summary.theme_id}")
        theme_reviews = reviews_by_theme.get(summary.theme_id, [])
        if not theme_reviews:
            raise ActionError(f"Missing review evidence for theme {summary.theme_id}")
        evidence.append(
            {
                "theme_id": summary.theme_id,
                "theme_name": summary.name,
                "mention_count": summary.mention_count,
                "share": round(summary.share, 4),
                "average_rating": round(summary.average_rating, 2),
                "negative_review_count": summary.negative_review_count,
                "recent_week_count": summary.recent_week_count,
                "recurring_phrases": _recurring_phrases(theme, theme_reviews),
            }
        )
    return evidence


def _extract_json(text: str) -> dict[str, object]:
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = JSON_OBJECT_RE.search(text)
    if not match:
        raise ActionError("Groq returned unusable output for insights/actions")
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ActionError("Groq returned unusable output for insights/actions") from exc
    if not isinstance(parsed, dict):
        raise ActionError("Groq returned unusable output for insights/actions")
    return parsed


def generate_insights_and_actions(
    client: SupportsChat,
    top_themes: list[ThemeSummary] | tuple[ThemeSummary, ...],
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    themes: tuple[ThemeConfig, ...] | list[ThemeConfig],
    *,
    action_count: int = 3,
) -> tuple[dict[str, str], list[ActionIdea]]:
    """Ask Groq for one insight and one concrete action per top theme."""

    if action_count != len(top_themes):
        # Pulse always wants one action per highlighted theme.
        action_count = len(top_themes)
    if action_count < 1:
        raise ActionError("action_count must be at least 1")

    evidence = build_theme_evidence(top_themes, themed_reviews, themes)
    theme_ids = [item["theme_id"] for item in evidence]

    system = (
        "You write concise product insights and concrete next actions for Groww "
        "weekly review pulses. Use only the provided theme metrics and recurring "
        "phrases. Never invent reviewer quotes, names, emails, or device ids. "
        "Return JSON only."
    )
    user = {
        "instruction": (
            "For each top theme, write one short insight (one sentence) and one "
            "concrete action for Product, Growth, Support, or Leadership. "
            "Ground each action in mention_count, negative_review_count, "
            "recent_week_count, and recurring_phrases."
        ),
        "themes": evidence,
        "response_schema": {
            "insights": [{"theme_id": "string", "insight": "string"}],
            "actions": [{"theme_id": "string", "text": "string"}],
        },
        "rules": [
            f"Return exactly {len(theme_ids)} insights, one per theme_id in order.",
            f"Return exactly {action_count} actions, one per theme_id in order.",
            "Each action must name a concrete next step.",
            "Do not include reviewer identity.",
        ],
    }

    raw = client.chat(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user)},
        ],
        temperature=0.2,
        max_tokens=700,
    )
    payload = _extract_json(raw)

    insights_raw = payload.get("insights")
    actions_raw = payload.get("actions")
    if not isinstance(insights_raw, list) or not isinstance(actions_raw, list):
        raise ActionError("Groq returned unusable output for insights/actions")

    insights: dict[str, str] = {}
    for item in insights_raw:
        if not isinstance(item, dict):
            continue
        theme_id = item.get("theme_id")
        insight = item.get("insight")
        if isinstance(theme_id, str) and isinstance(insight, str) and insight.strip():
            insights[theme_id] = insight.strip()

    name_by_id = {summary.theme_id: summary.name for summary in top_themes}
    actions: list[ActionIdea] = []
    for item in actions_raw:
        if not isinstance(item, dict):
            continue
        theme_id = item.get("theme_id")
        text = item.get("text")
        if not isinstance(theme_id, str) or not isinstance(text, str) or not text.strip():
            continue
        if theme_id not in name_by_id:
            continue
        actions.append(
            ActionIdea(
                theme_id=theme_id,
                theme_name=name_by_id[theme_id],
                text=text.strip(),
            )
        )

    missing_insights = [theme_id for theme_id in theme_ids if theme_id not in insights]
    if missing_insights:
        raise ActionError(
            f"Groq returned incomplete insights for themes: {', '.join(missing_insights)}"
        )
    if len(actions) < action_count:
        raise ActionError(
            f"Groq returned fewer than {action_count} usable actions"
        )

    # Keep one action per top theme in theme order when possible.
    ordered_actions: list[ActionIdea] = []
    used: set[str] = set()
    actions_by_theme = {action.theme_id: action for action in actions}
    for theme_id in theme_ids:
        action = actions_by_theme.get(theme_id)
        if action is None:
            continue
        ordered_actions.append(action)
        used.add(theme_id)
    for action in actions:
        if len(ordered_actions) >= action_count:
            break
        if action.theme_id in used:
            continue
        ordered_actions.append(action)
        used.add(action.theme_id)

    if len(ordered_actions) < action_count:
        raise ActionError(f"Groq returned fewer than {action_count} usable actions")

    return insights, ordered_actions[:action_count]
