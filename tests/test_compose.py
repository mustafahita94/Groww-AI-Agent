"""Phase 4 Groq weekly report composition tests."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from pulse.actions import build_theme_evidence
from pulse.cluster import assign_themes
from pulse.compose import ComposeError, compose_pulse, word_count
from pulse.config import load_config
from pulse.ingest import load_reviews
from pulse.llm.groq import GroqClient, GroqError, load_groq_settings
from pulse.models import ActionIdea, Quote, ThemeSummary, ThemedReview
from pulse.quotes import select_quotes
from pulse.rank import rank_themes
from pulse.sanitize import sanitize_reviews
from pulse.window import filter_window

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "groww_reviews_sample.csv"
RUN_DATE = date(2026, 12, 12)


class StubGroq:
    """Deterministic Groq stand-in for unit tests."""

    def __init__(self) -> None:
        self.calls: list[list[dict[str, str]]] = []
        self.seen_payloads: list[dict[str, object]] = []

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 900,
    ) -> str:
        self.calls.append(messages)
        user = json.loads(messages[-1]["content"])
        self.seen_payloads.append(user)

        if "themes" in user:
            insights = []
            actions = []
            for theme in user["themes"]:
                theme_id = theme["theme_id"]
                name = theme["theme_name"]
                insights.append(
                    {
                        "theme_id": theme_id,
                        "insight": (
                            f"{name} shows recurring friction with "
                            f"{theme.get('negative_review_count', 0)} negative reviews."
                        ),
                    }
                )
                actions.append(
                    {
                        "theme_id": theme_id,
                        "text": (
                            f"Review the top failure modes for {name} using "
                            f"{theme.get('mention_count', 0)} mentions and publish a fix plan."
                        ),
                    }
                )
            return json.dumps({"insights": insights, "actions": actions})

        if "body" in user.get("response_schema", {}):
            quotes = user["quotes"]
            themes = user["top_themes"]
            actions = user["actions"]
            facts = user["fixed_facts"]
            lines = [
                "Groww Weekly Review Pulse",
                f"Period: {facts['period_start']} to {facts['period_end']}",
                f"Reviews analyzed: {facts['review_count']}",
                f"Average rating: {facts['average_rating']}",
                "",
                "Top themes",
            ]
            for index, theme in enumerate(themes, start=1):
                lines.append(
                    f"{index}. {theme['name']} — {theme['mention_count']} reviews. {theme['insight']}"
                )
            lines.extend(["", "What users said"])
            for quote in quotes:
                lines.append(f'- "{quote["text"]}" ({quote["rating"]} stars)')
            lines.extend(["", "Next actions"])
            for index, action in enumerate(actions, start=1):
                lines.append(f"{index}. {action['theme_name']}: {action['text']}")
            return json.dumps({"body": "\n".join(lines) + "\n"})

        raise AssertionError(f"Unexpected stub payload keys: {sorted(user)}")


def _fixture_inputs() -> tuple[
    list[ThemedReview],
    tuple[ThemeSummary, ...],
    list[Quote],
    date,
    date,
]:
    config = load_config()
    raw = load_reviews(FIXTURE_PATH)
    sanitized = sanitize_reviews(raw)
    windowed = filter_window(sanitized, window_weeks=10, run_date=RUN_DATE)
    themed = assign_themes(windowed.reviews, config.themes)
    ranked = rank_themes(themed, config.themes, period_end=windowed.period_end, top_n=3)
    quotes = select_quotes(themed, ranked.top_themes, quote_count=3)
    return themed, ranked.top_themes, quotes, windowed.period_start, windowed.period_end


def test_compose_names_top_three_themes_and_keeps_quotes_verbatim() -> None:
    config = load_config()
    themed, top, quotes, period_start, period_end = _fixture_inputs()
    client = StubGroq()

    pulse = compose_pulse(
        client=client,
        themed_reviews=themed,
        top_themes=top,
        themes=config.themes,
        quotes=quotes,
        period_start=period_start,
        period_end=period_end,
        max_words=250,
    )

    assert pulse.title == "Groww Weekly Review Pulse"
    assert len(pulse.quotes) == 3
    assert len(pulse.actions) == 3
    assert word_count(pulse.body) <= 250
    assert pulse.word_count == word_count(pulse.body)

    for theme in top:
        assert theme.name in pulse.body
    for quote in quotes:
        assert quote.text in pulse.body
        assert f'"{quote.text}"' in pulse.body

    assert all(isinstance(action, ActionIdea) for action in pulse.actions)
    assert client.calls, "Groq should be called for insights/actions"


def test_compose_never_sends_raw_identity_fields_to_llm() -> None:
    config = load_config()
    themed, top, quotes, period_start, period_end = _fixture_inputs()
    client = StubGroq()

    compose_pulse(
        client=client,
        themed_reviews=themed,
        top_themes=top,
        themes=config.themes,
        quotes=quotes,
        period_start=period_start,
        period_end=period_end,
    )

    serialized = json.dumps(client.seen_payloads)
    for banned in (
        "Sample Reviewer",
        "reviewer.a@example.com",
        "device-sample",
        "source_fields",
        "user_email",
        "device_id",
        "reviewer_name",
    ):
        assert banned not in serialized

    evidence = build_theme_evidence(top, themed, config.themes)
    assert evidence
    evidence_blob = json.dumps(evidence)
    assert "Sample Reviewer" not in evidence_blob
    assert "device-sample" not in evidence_blob


def test_compose_contains_exactly_three_actions() -> None:
    config = load_config()
    themed, top, quotes, period_start, period_end = _fixture_inputs()
    pulse = compose_pulse(
        client=StubGroq(),
        themed_reviews=themed,
        top_themes=top,
        themes=config.themes,
        quotes=quotes,
        period_start=period_start,
        period_end=period_end,
    )
    assert len(pulse.actions) == 3
    assert "Next actions" in pulse.body


def test_missing_groq_api_key_fails_clearly(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GROQ_BASE_URL", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("GROQ_MODEL=openai/gpt-oss-120b\n", encoding="utf-8")

    with pytest.raises(GroqError, match="GROQ_API_KEY is missing"):
        load_groq_settings(project_root=tmp_path)

    with pytest.raises(GroqError, match="GROQ_API_KEY is missing"):
        GroqClient(project_root=tmp_path)


def test_groq_settings_default_model_is_gpt_oss_120b(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    settings = load_groq_settings(project_root=tmp_path)
    assert settings.model == "openai/gpt-oss-120b"
    assert settings.base_url == "https://api.groq.com/openai/v1"


def test_compose_fails_when_top_theme_evidence_missing() -> None:
    config = load_config()
    themed, top, quotes, period_start, period_end = _fixture_inputs()
    with pytest.raises(ComposeError, match="Missing top-theme evidence"):
        compose_pulse(
            client=StubGroq(),
            themed_reviews=themed,
            top_themes=[],
            themes=config.themes,
            quotes=quotes,
            period_start=period_start,
            period_end=period_end,
        )


def test_compose_fails_on_unusable_groq_output() -> None:
    class BadGroq:
        def chat(self, messages, *, temperature=0.2, max_tokens=900) -> str:
            return "not-json-and-not-useful"

    config = load_config()
    themed, top, quotes, period_start, period_end = _fixture_inputs()
    with pytest.raises(ComposeError, match="unusable"):
        compose_pulse(
            client=BadGroq(),
            themed_reviews=themed,
            top_themes=top,
            themes=config.themes,
            quotes=quotes,
            period_start=period_start,
            period_end=period_end,
        )
