"""Phase 7 Google Docs MCP delivery tests."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from pulse.mcp.client import DOCS_TOOL_NAME, McpError
from pulse.mcp.docs import (
    DocsDeliveryError,
    build_docs_append_text,
    publish_pulse_to_docs,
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
        self.tools = tools if tools is not None else [DOCS_TOOL_NAME, "send_email"]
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
        doc_id = arguments["document_id"]
        return {
            "isError": False,
            "structuredContent": {
                "status": "preview" if arguments.get("dry_run") else "success",
                "operation": "update_google_doc",
                "request_id": arguments["request_id"],
                "replayed": False,
                "write_status": "not_attempted" if arguments.get("dry_run") else "applied",
                "summary": "stubbed update",
                "data": {
                    "document_id": doc_id,
                    "document_url": f"https://docs.google.com/document/d/{doc_id}/edit",
                },
                "error": None,
            },
            "content": [{"type": "text", "text": "ok"}],
        }


def test_build_docs_append_text_includes_period_heading() -> None:
    pulse = _sample_pulse()
    text = build_docs_append_text(pulse, title_prefix="Groww Weekly Review Pulse")
    assert "Groww Weekly Review Pulse — 2026-12-12" in text
    assert "Top themes" in text
    assert "Withdrawal took three days" in text
    assert "End of weekly pulse" not in text


def test_publish_only_for_validated_cleaned_pulse(tmp_path: Path) -> None:
    pulse = _sample_pulse()
    client = StubMcp()

    result = publish_pulse_to_docs(
        pulse,
        document_id="doc-abc-123",
        title_prefix="Groww Weekly Review Pulse",
        client=client,
        output_dir=tmp_path,
        dry_run=True,
    )

    assert result.document_id == "doc-abc-123"
    assert "docs.google.com/document/d/doc-abc-123" in result.document_url
    assert result.dry_run is True
    assert len(client.calls) == 1
    name, args = client.calls[0]
    assert name == DOCS_TOOL_NAME
    assert args["document_id"] == "doc-abc-123"
    assert args["mode"] == "append_and_format"
    assert args["dry_run"] is True
    assert args["request_id"].startswith("pulse-docs-")
    assert args["request_id"] != "pulse-docs-2026-12-12"
    assert "Groww Weekly Review Pulse — 2026-12-12" in args["text"]
    assert isinstance(args.get("formatting"), list) and args["formatting"]
    assert any(
        item.get("paragraph_style", {}).get("named_style_type") == "HEADING_1"
        for item in args["formatting"]
    )
    assert any(
        item.get("paragraph_style", {}).get("named_style_type") == "HEADING_2"
        for item in args["formatting"]
    )
    assert "Top themes" in args["text"]
    assert "End of weekly pulse" not in args["text"]
    assert "Sample Reviewer" not in args["text"]
    assert "@" not in args["text"]

    index = json.loads((tmp_path / "doc_index.json").read_text(encoding="utf-8"))
    assert index["document_id"] == "doc-abc-123"
    assert index["request_id"] == result.request_id
    assert index["dry_run"] is True


def test_privacy_scan_blocks_mcp_call(tmp_path: Path) -> None:
    pulse = _sample_pulse()
    pulse.body = pulse.body + "\nContact me at user@example.com for details.\n"
    client = StubMcp()

    with pytest.raises(DocsDeliveryError, match="privacy scan"):
        publish_pulse_to_docs(
            pulse,
            document_id="doc-abc-123",
            title_prefix="Groww Weekly Review Pulse",
            client=client,
            output_dir=tmp_path,
            dry_run=True,
        )
    assert client.calls == []


def test_missing_docs_tool_fails_closed(tmp_path: Path) -> None:
    pulse = _sample_pulse()
    client = StubMcp(tools=["send_email"])

    with pytest.raises(DocsDeliveryError, match="unavailable"):
        publish_pulse_to_docs(
            pulse,
            document_id="doc-abc-123",
            title_prefix="Groww Weekly Review Pulse",
            client=client,
            output_dir=tmp_path,
        )


def test_document_id_must_not_be_url(tmp_path: Path) -> None:
    pulse = _sample_pulse()
    client = StubMcp()
    with pytest.raises(DocsDeliveryError, match="document ID"):
        publish_pulse_to_docs(
            pulse,
            document_id="https://docs.google.com/document/d/abc/edit",
            title_prefix="Groww Weekly Review Pulse",
            client=client,
            output_dir=tmp_path,
        )
    assert client.calls == []
