"""Phase 5 validation and local artifact tests."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from pulse.artifacts import write_artifacts
from pulse.cluster import assign_themes
from pulse.compose import compose_pulse, word_count
from pulse.config import load_config
from pulse.ingest import load_reviews
from pulse.models import ActionIdea, PulsePayload, Quote, ThemeSummary, ThemedReview
from pulse.quotes import select_quotes
from pulse.rank import rank_themes
from pulse.sanitize import sanitize_reviews
from pulse.validate import ValidationResult, validate_local, validate_pulse
from pulse.window import filter_window

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "groww_reviews_sample.csv"
RUN_DATE = date(2026, 12, 12)


class StubGroq:
    def __init__(self, *, passed: bool = True, failures: list[str] | None = None, raw: str | None = None) -> None:
        self.passed = passed
        self.failures = failures or []
        self.raw = raw
        self.calls: list[list[dict[str, str]]] = []

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 900,
    ) -> str:
        self.calls.append(messages)
        if self.raw is not None:
            return self.raw
        user = json.loads(messages[-1]["content"])
        if "themes" in user:
            insights = []
            actions = []
            for theme in user["themes"]:
                insights.append(
                    {
                        "theme_id": theme["theme_id"],
                        "insight": f"{theme['theme_name']} needs a focused follow-up this week.",
                    }
                )
                actions.append(
                    {
                        "theme_id": theme["theme_id"],
                        "text": f"Triage {theme['theme_name']} using {theme['mention_count']} mentions.",
                    }
                )
            return json.dumps({"insights": insights, "actions": actions})
        if "facts" in user or "fixed_facts" in user or "report" in json.dumps(user):
            return json.dumps({"passed": self.passed, "failures": self.failures})
        raise AssertionError("Unexpected stub payload")


def _pipeline_inputs() -> tuple[
    list[ThemedReview],
    tuple[ThemeSummary, ...],
    tuple[ThemeSummary, ...],
    list[Quote],
    date,
    date,
    PulsePayload,
]:
    config = load_config()
    raw = load_reviews(FIXTURE_PATH)
    sanitized = sanitize_reviews(raw)
    windowed = filter_window(sanitized, window_weeks=10, run_date=RUN_DATE)
    themed = assign_themes(windowed.reviews, config.themes)
    ranked = rank_themes(themed, config.themes, period_end=windowed.period_end, top_n=3)
    quotes = select_quotes(themed, ranked.top_themes, quote_count=3)
    pulse = compose_pulse(
        client=StubGroq(),
        themed_reviews=themed,
        top_themes=ranked.top_themes,
        themes=config.themes,
        quotes=quotes,
        period_start=windowed.period_start,
        period_end=windowed.period_end,
        max_words=250,
    )
    return (
        themed,
        ranked.ranked_themes,
        ranked.top_themes,
        quotes,
        windowed.period_start,
        windowed.period_end,
        pulse,
    )


def _clone_pulse(pulse: PulsePayload, **changes: object) -> PulsePayload:
    data = {
        "title": pulse.title,
        "period_start": pulse.period_start,
        "period_end": pulse.period_end,
        "review_count": pulse.review_count,
        "average_rating": pulse.average_rating,
        "top_themes": list(pulse.top_themes),
        "quotes": list(pulse.quotes),
        "actions": list(pulse.actions),
        "body": pulse.body,
        "word_count": pulse.word_count,
    }
    data.update(changes)
    return PulsePayload(**data)  # type: ignore[arg-type]


def test_valid_pulse_writes_four_artifacts_after_local_and_groq_pass(tmp_path: Path) -> None:
    themed, ranked, top, _quotes, period_start, period_end, pulse = _pipeline_inputs()
    client = StubGroq(passed=True)

    result = validate_pulse(
        pulse=pulse,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
        client=client,
    )
    assert result.passed
    assert result.local_passed
    assert result.groq_passed
    assert client.calls

    paths = write_artifacts(
        validation=result,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        pulse=pulse,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
        processed_dir=tmp_path / "processed",
        output_dir=tmp_path / "output",
    )

    assert paths.reviews_sanitized is not None and paths.reviews_sanitized.is_file()
    assert paths.theme_summary is not None and paths.theme_summary.is_file()
    assert paths.weekly_pulse is not None and paths.weekly_pulse.is_file()
    assert paths.run_summary.is_file()

    reviews_payload = json.loads(paths.reviews_sanitized.read_text(encoding="utf-8"))
    assert reviews_payload
    assert "source_fields" not in reviews_payload[0]
    assert "reviewer_name" not in json.dumps(reviews_payload)
    assert paths.weekly_pulse.read_text(encoding="utf-8") == (
        pulse.body if pulse.body.endswith("\n") else pulse.body + "\n"
    )

    summary = json.loads(paths.run_summary.read_text(encoding="utf-8"))
    assert summary["validation_passed"] is True
    assert summary["delivery_status"] == "not_started"


def test_invented_quote_text_fails_validation() -> None:
    themed, ranked, top, quotes, period_start, period_end, pulse = _pipeline_inputs()
    invented = Quote(
        text="This invented complaint never appeared in any sanitized review at all.",
        rating=1,
        theme_id=quotes[0].theme_id,
        run_id=quotes[0].run_id,
        source_field="text",
    )
    body = pulse.body.replace(quotes[0].text, invented.text, 1)
    bad = _clone_pulse(pulse, quotes=[invented, quotes[1], quotes[2]], body=body, word_count=word_count(body))

    result = validate_local(
        pulse=bad,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
    )
    assert not result.passed
    assert any("contiguous span" in item for item in result.failures)


def test_sixth_theme_fails_validation() -> None:
    themed, ranked, top, _quotes, period_start, period_end, pulse = _pipeline_inputs()
    extra = list(ranked) + [
        ThemeSummary(
            theme_id="extra_theme",
            name="Extra Theme",
            mention_count=1,
            share=0.01,
            average_rating=1.0,
            negative_review_count=1,
            rank=6,
        )
    ]
    result = validate_local(
        pulse=pulse,
        themed_reviews=themed,
        ranked_themes=extra,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
    )
    assert not result.passed
    assert any("maximum of 5" in item for item in result.failures)


def test_excess_words_fail_validation() -> None:
    themed, ranked, top, _quotes, period_start, period_end, pulse = _pipeline_inputs()
    padded = pulse.body + " " + " ".join(["word"] * 260)
    bad = _clone_pulse(pulse, body=padded, word_count=word_count(padded))

    result = validate_local(
        pulse=bad,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
    )
    assert not result.passed
    assert any("exceeds" in item for item in result.failures)


def test_leftover_pii_fails_validation() -> None:
    themed, ranked, top, _quotes, period_start, period_end, pulse = _pipeline_inputs()
    dirty_body = pulse.body + "\nContact reviewer.a@example.com for details.\n"
    bad = _clone_pulse(pulse, body=dirty_body, word_count=word_count(dirty_body))

    result = validate_local(
        pulse=bad,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
    )
    assert not result.passed
    assert any("identity" in item.lower() for item in result.failures)


def test_short_quotes_fail_validation() -> None:
    themed, ranked, top, quotes, period_start, period_end, pulse = _pipeline_inputs()
    short = Quote(
        text="Too short span",
        rating=1,
        theme_id=quotes[0].theme_id,
        run_id=quotes[0].run_id,
        source_field="text",
    )
    # Plant the short span into both quote list and body so the length check fires.
    body = pulse.body.replace(quotes[0].text, short.text, 1)
    bad = _clone_pulse(pulse, quotes=[short, quotes[1], quotes[2]], body=body, word_count=word_count(body))

    result = validate_local(
        pulse=bad,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
    )
    assert not result.passed
    assert any("at least 8 words" in item or "contiguous span" in item for item in result.failures)


def test_raw_identity_bearing_payloads_are_rejected() -> None:
    themed, ranked, top, _quotes, period_start, period_end, pulse = _pipeline_inputs()
    dirty = SimpleNamespace(
        run_id="raw-1",
        rating=1,
        title="Withdrawal pending for many days now",
        text="Withdrawal has been pending since Monday and support has not replied yet.",
        reviewed_at=date(2026, 11, 18),
        theme_id=top[0].theme_id,
        match_score=1.0,
        source_fields={
            "reviewer_name": "Sample Reviewer A",
            "user_email": "reviewer.a@example.com",
            "device_id": "device-sample-001",
        },
    )

    result = validate_local(
        pulse=pulse,
        themed_reviews=[dirty, *themed],  # type: ignore[list-item]
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
    )
    assert not result.passed
    assert any("source_fields" in item for item in result.failures)


def test_stubbed_groq_validation_success_and_failure(tmp_path: Path) -> None:
    themed, ranked, top, _quotes, period_start, period_end, pulse = _pipeline_inputs()

    ok = validate_pulse(
        pulse=pulse,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
        client=StubGroq(passed=True),
    )
    assert ok.passed and ok.groq_passed

    failed = validate_pulse(
        pulse=pulse,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
        client=StubGroq(passed=False, failures=["Quotes appear rewritten"]),
    )
    assert not failed.passed
    assert failed.local_passed
    assert not failed.groq_passed
    assert "Quotes appear rewritten" in failed.failures

    # Unusable / truncated Groq JSON must not block a locally valid pulse
    # (free-tier 429 / empty gpt-oss content was snapping 4w chips back to 2w).
    unusable = validate_pulse(
        pulse=pulse,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
        client=StubGroq(raw="not-json"),
    )
    assert unusable.passed
    assert unusable.local_passed
    assert not unusable.groq_passed

    # Failed validation writes summary only and skips publishable pulse.
    paths = write_artifacts(
        validation=failed,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        pulse=pulse,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
        processed_dir=tmp_path / "processed",
        output_dir=tmp_path / "output",
    )
    assert paths.weekly_pulse is None
    assert paths.reviews_sanitized is None
    assert paths.theme_summary is None
    assert paths.run_summary.is_file()
    summary = json.loads(paths.run_summary.read_text(encoding="utf-8"))
    assert summary["validation_passed"] is False
    assert summary["delivery_status"] == "blocked"
    assert not (tmp_path / "output" / "weekly_pulse.md").exists()


def test_groq_cannot_override_failed_local_check() -> None:
    themed, ranked, top, quotes, period_start, period_end, pulse = _pipeline_inputs()
    invented = Quote(
        text="Completely fabricated wording that is not present in sanitized reviews.",
        rating=1,
        theme_id=quotes[0].theme_id,
        run_id=quotes[0].run_id,
        source_field="text",
    )
    body = pulse.body.replace(quotes[0].text, invented.text, 1)
    bad = _clone_pulse(pulse, quotes=[invented, quotes[1], quotes[2]], body=body, word_count=word_count(body))
    client = StubGroq(passed=True)

    result = validate_pulse(
        pulse=bad,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
        client=client,
    )
    assert not result.passed
    assert not result.local_passed
    assert not result.groq_passed
    assert not client.calls


def test_missing_groq_key_fails_validation_clearly(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    themed, ranked, top, _quotes, period_start, period_end, pulse = _pipeline_inputs()
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    (tmp_path / ".env").write_text("", encoding="utf-8")

    result = validate_pulse(
        pulse=pulse,
        themed_reviews=themed,
        ranked_themes=ranked,
        top_themes=top,
        window_weeks=10,
        period_start=period_start,
        period_end=period_end,
        client=None,
        project_root=tmp_path,
    )
    assert not result.passed
    assert result.local_passed
    assert any("GROQ_API_KEY" in item for item in result.failures)
