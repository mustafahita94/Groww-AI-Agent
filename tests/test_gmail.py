"""Phase 8 Gmail MCP delivery tests."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from pulse.mcp.client import EMAIL_TOOL_NAME, McpError
from pulse.mcp.gmail import (
    GmailDeliveryError,
    build_email_body,
    build_email_subject,
    normalize_recipient,
    send_pulse_email,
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
        text="Investigate delayed withdrawals this week.",
    )
    body = "\n".join(
        [
            "Groww Weekly Review Pulse",
            "Period: 2026-10-03 to 2026-12-12",
            "Top themes",
            "1. Payments, deposits, and withdrawals — delayed withdrawals.",
            "What users said",
            f'- "{quote.text}" (1 stars)',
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


class StubMcp:
    def __init__(
        self,
        *,
        tools: list[str] | None = None,
        fail_call: bool = False,
        fail_require: bool = False,
    ) -> None:
        self.tools = tools if tools is not None else ["update_google_doc", EMAIL_TOOL_NAME]
        self.fail_call = fail_call
        self.fail_require = fail_require
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def list_tools(self):  # pragma: no cover - exercised via require_tool
        from pulse.mcp.client import McpTool

        return [McpTool(name=name) for name in self.tools]

    def require_tool(self, name: str):
        from pulse.mcp.client import McpTool

        if self.fail_require or name not in self.tools:
            raise McpError(f"Required MCP tool '{name}' is unavailable")
        return McpTool(name=name)

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, arguments))
        if self.fail_call:
            raise McpError("stubbed MCP failure")
        return {
            "isError": False,
            "structuredContent": {
                "status": "preview" if arguments.get("dry_run") else "success",
                "operation": "send_email",
                "request_id": arguments["request_id"],
                "replayed": False,
                "write_status": "not_attempted" if arguments.get("dry_run") else "applied",
                "summary": "stubbed send",
                "data": {
                    "message_id": "msg-stub-001",
                    "thread_id": "thread-stub-001",
                    "accepted_for_sending": not arguments.get("dry_run"),
                },
                "error": None,
            },
            "content": [{"type": "text", "text": "ok"}],
        }


def test_normalize_recipient_requires_bare_email() -> None:
    assert normalize_recipient("self@example.com") == "self@example.com"
    with pytest.raises(GmailDeliveryError, match="bare email"):
        normalize_recipient("Self <self@example.com>")
    with pytest.raises(GmailDeliveryError, match="valid bare email"):
        normalize_recipient("self")


def test_build_email_includes_pulse_and_doc_link() -> None:
    pulse = _sample_pulse()
    subject = build_email_subject(pulse, title_prefix="Groww Weekly Review Pulse")
    assert subject == "Groww Weekly Review Pulse — 2026-12-12"

    body = build_email_body(
        pulse,
        doc_link="https://docs.google.com/document/d/doc-abc/edit",
        title_prefix="Groww Weekly Review Pulse",
    )
    assert "<!DOCTYPE html>" in body
    assert "Groww Weekly Review Pulse — 2026-12-12" in body
    assert "Withdrawal took three days" in body
    assert 'href="https://docs.google.com/document/d/doc-abc/edit"' in body
    assert "Open the Google Doc" in body
    assert "Sample Reviewer" not in body


def test_send_email_dry_run_payload(tmp_path: Path) -> None:
    del tmp_path  # unused; kept for pytest symmetry with docs tests
    pulse = _sample_pulse()
    client = StubMcp()
    doc_link = "https://docs.google.com/document/d/doc-abc/edit"

    result = send_pulse_email(
        pulse,
        recipient="alias@example.com",
        title_prefix="Groww Weekly Review Pulse",
        client=client,
        doc_link=doc_link,
        dry_run=True,
    )

    assert result.dry_run is True
    assert result.recipient == "alias@example.com"
    assert result.message_id == "msg-stub-001"
    assert result.request_id.startswith("pulse-email-")
    assert result.request_id != "pulse-email-2026-12-12"
    assert len(client.calls) == 1
    name, args = client.calls[0]
    assert name == EMAIL_TOOL_NAME
    assert args["to"] == ["alias@example.com"]
    assert args["subject"] == "Groww Weekly Review Pulse — 2026-12-12"
    assert args["body_format"] == "html"
    assert args["dry_run"] is True
    assert args["request_id"] == result.request_id
    assert args["request_id"].startswith("pulse-email-")
    assert "Withdrawal took three days" in args["body"]
    assert doc_link in args["body"]
    assert "<h1" in args["body"]
    assert "Sample Reviewer" not in args["body"]
    assert "alias@example.com" not in args["body"]  # recipient stays in `to`, not body


def test_privacy_scan_blocks_mcp_call() -> None:
    pulse = _sample_pulse()
    pulse.body = pulse.body + "\nContact me at user@example.com for details.\n"
    client = StubMcp()

    with pytest.raises(GmailDeliveryError, match="privacy scan"):
        send_pulse_email(
            pulse,
            recipient="alias@example.com",
            title_prefix="Groww Weekly Review Pulse",
            client=client,
            dry_run=True,
        )
    assert client.calls == []


def test_missing_email_tool_fails_closed() -> None:
    pulse = _sample_pulse()
    client = StubMcp(tools=["update_google_doc"])

    with pytest.raises(GmailDeliveryError, match="unavailable"):
        send_pulse_email(
            pulse,
            recipient="alias@example.com",
            title_prefix="Groww Weekly Review Pulse",
            client=client,
        )


def test_require_doc_link_without_link_fails() -> None:
    pulse = _sample_pulse()
    client = StubMcp()

    with pytest.raises(GmailDeliveryError, match="Doc link is required"):
        send_pulse_email(
            pulse,
            recipient="alias@example.com",
            title_prefix="Groww Weekly Review Pulse",
            client=client,
            doc_link=None,
            require_doc_link=True,
            dry_run=True,
        )
    assert client.calls == []
