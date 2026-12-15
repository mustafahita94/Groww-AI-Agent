"""Delivery formatting helpers for Docs headings and HTML email."""

from __future__ import annotations

from datetime import date

from pulse.format_delivery import (
    build_docs_report,
    build_email_html,
    html_to_scan_text,
    utf16_len,
)
from pulse.models import ActionIdea, PulsePayload, Quote, ThemeSummary


def _sample_pulse() -> PulsePayload:
    theme = ThemeSummary(
        theme_id="payments",
        name="Payments, deposits, and withdrawals",
        mention_count=4,
        share=0.4,
        average_rating=2.0,
        negative_review_count=3,
        rank=1,
    )
    quote = Quote(
        text="Withdrawal took three days and support did not help me",
        rating=1,
        theme_id="payments",
        run_id="r1",
        source_field="text",
    )
    action = ActionIdea(
        theme_id="payments",
        theme_name=theme.name,
        text="Product: Investigate delayed withdrawals this week.",
    )
    body = "\n".join(
        [
            "Groww Weekly Review Pulse",
            "Period: 2026-10-03 to 2026-12-12",
            "Reviews analyzed: 10",
            "Average rating: 2.5",
            "",
            "Top themes",
            "1. Payments, deposits, and withdrawals — 4 reviews (40%). Delayed withdrawals keep hurting trust.",
            "",
            "What users said",
            f'- "{quote.text}" (1 stars)',
            "",
            "Next actions",
            f"1. {action.theme_name}: {action.text}",
        ]
    )
    return PulsePayload(
        title="Groww Weekly Review Pulse",
        period_start=date(2026, 10, 3),
        period_end=date(2026, 12, 12),
        review_count=10,
        average_rating=2.5,
        top_themes=[theme],
        quotes=[quote],
        actions=[action],
        body=body,
        word_count=len(body.split()),
    )


def test_docs_report_is_professional() -> None:
    pulse = _sample_pulse()
    text, formatting = build_docs_report(
        pulse, title_prefix="Groww Weekly Review Pulse"
    )

    assert "Groww Weekly Review Pulse — 2026-12-12" in text
    assert "Top themes" in text
    assert "What users said" in text
    assert "Next actions" in text
    assert "4 reviews · 40% of analyzed set" in text
    assert "PRODUCT" in text
    assert "Rating  1★" in text or "Rating 1★" in text
    assert "────────────────────────────────────────" not in text
    assert "End of weekly pulse" not in text
    assert "confidential" not in text.lower()
    assert text.count("Groww Weekly Review Pulse") == 1

    assert any(item.get("text_style", {}).get("bold") for item in formatting)
    assert any(item.get("text_style", {}).get("italic") for item in formatting)
    assert any(
        item.get("text_style", {}).get("foreground_color") == "#006B47"
        for item in formatting
    )
    assert any(
        item.get("paragraph_style", {}).get("named_style_type") == "HEADING_1"
        for item in formatting
    )
    assert any(
        item.get("paragraph_style", {}).get("named_style_type") == "HEADING_2"
        for item in formatting
    )
    for item in formatting:
        target = item["target"]
        assert target["type"] == "appended_range"
        assert 0 <= target["start_offset"] < target["end_offset"] <= utf16_len(text)


def test_email_html_is_scannable_and_linkable() -> None:
    pulse = _sample_pulse()
    html_body = build_email_html(
        pulse,
        doc_link="https://docs.google.com/document/d/abc/edit",
        title_prefix="Groww Weekly Review Pulse",
    )
    assert "<h1" in html_body
    assert "<h2" in html_body
    assert "Top themes" in html_body
    assert "What users said" in html_body
    assert "Next actions" in html_body
    assert "#006B47" in html_body
    assert "Open the Google Doc" in html_body
    assert "Product" in html_body
    scan = html_to_scan_text(html_body)
    assert "Withdrawal took three days" in scan
    assert "<" not in scan
