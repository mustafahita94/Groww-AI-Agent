"""Publish a validated cleaned pulse to Google Docs via MCP update_google_doc."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pulse.format_delivery import build_docs_append_text as _build_docs_append_text
from pulse.format_delivery import build_docs_report
from pulse.mcp.client import DOCS_TOOL_NAME, McpClient, McpError, SupportsMcp, new_request_id
from pulse.models import PulsePayload
from pulse.validate import scan_identity_patterns

URL_RE = re.compile(r"^https?://", re.IGNORECASE)


class DocsDeliveryError(RuntimeError):
    """Raised when Docs MCP delivery fails after local artifacts exist."""


@dataclass(frozen=True)
class DocPublishResult:
    document_id: str
    document_url: str
    request_id: str
    dry_run: bool
    summary: str
    raw_result: dict[str, Any]


def _as_date_text(value: date | str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    return text[:10] if text else ""


def _normalize_document_id(document_id: str) -> str:
    value = (document_id or "").strip()
    if not value:
        raise DocsDeliveryError("GOOGLE_DOC_ID / doc_id is required for Docs delivery")
    if URL_RE.match(value) or "/" in value or "?" in value or "#" in value:
        raise DocsDeliveryError(
            "document_id must be a Google document ID, not a URL or path"
        )
    return value


def build_docs_append_text(
    pulse: PulsePayload,
    *,
    title_prefix: str,
) -> str:
    try:
        return _build_docs_append_text(pulse, title_prefix=title_prefix)
    except ValueError as exc:
        raise DocsDeliveryError(str(exc)) from exc


def _extract_tool_payload(result: dict[str, Any]) -> dict[str, Any]:
    structured = result.get("structuredContent") or result.get("structured_content")
    if isinstance(structured, dict):
        return structured

    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return result


def _document_url_from_payload(document_id: str, payload: dict[str, Any]) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    for key in ("document_url", "documentUrl", "url"):
        value = data.get(key) if isinstance(data, dict) else None
        if isinstance(value, str) and value.strip():
            return value.strip()
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return f"https://docs.google.com/document/d/{document_id}/edit"


def _summary_from_payload(payload: dict[str, Any]) -> str:
    summary = payload.get("summary")
    if isinstance(summary, str) and summary.strip():
        return summary.strip()
    status = payload.get("status")
    if isinstance(status, str) and status.strip():
        return status.strip()
    return "update_google_doc completed"


def write_doc_index(
    path: Path,
    *,
    period_end: str,
    document_id: str,
    document_url: str,
    request_id: str,
    dry_run: bool,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "period_end": period_end,
        "document_id": document_id,
        "document_url": document_url,
        "request_id": request_id,
        "dry_run": dry_run,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def publish_pulse_to_docs(
    pulse: PulsePayload,
    *,
    document_id: str,
    title_prefix: str,
    client: SupportsMcp,
    output_dir: str | Path,
    dry_run: bool = False,
    request_id: str | None = None,
) -> DocPublishResult:
    """Append a validated cleaned pulse to an existing Google Doc through MCP."""

    doc_id = _normalize_document_id(document_id)
    try:
        append_text, formatting = build_docs_report(pulse, title_prefix=title_prefix)
    except ValueError as exc:
        raise DocsDeliveryError(str(exc)) from exc
    if not formatting:
        raise DocsDeliveryError(
            "Unable to build Docs formatting instructions for the pulse body"
        )

    identity_hits = scan_identity_patterns(append_text)
    if identity_hits:
        raise DocsDeliveryError(
            "Doc body failed privacy scan before MCP call: "
            + ", ".join(sorted(set(identity_hits)))
        )

    period_end = _as_date_text(pulse.period_end) or "unknown"
    # Unique per publish so formatting payload changes are not blocked by
    # MCP IDEMPOTENCY_CONFLICT against an earlier pulse-docs-{date} key.
    req_id = request_id or new_request_id("pulse-docs")

    try:
        client.require_tool(DOCS_TOOL_NAME)
        raw_result = client.call_tool(
            DOCS_TOOL_NAME,
            {
                "request_id": req_id,
                "document_id": doc_id,
                "mode": "append_and_format",
                "text": append_text,
                "formatting": formatting,
                "dry_run": dry_run,
            },
        )
    except McpError as exc:
        raise DocsDeliveryError(str(exc)) from exc

    payload = _extract_tool_payload(raw_result)
    status = payload.get("status")
    if status == "failed":
        error = payload.get("error") or {}
        message = error.get("message") if isinstance(error, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        if not message and isinstance(error, str):
            message = error
        detail = message or "update_google_doc failed"
        if code:
            detail = f"{code}: {detail}"
        raise DocsDeliveryError(detail)

    document_url = _document_url_from_payload(doc_id, payload)
    # Guard against accidental local-file URLs from malformed payloads.
    parsed = urlparse(document_url)
    if parsed.scheme not in {"http", "https"}:
        document_url = f"https://docs.google.com/document/d/{doc_id}/edit"

    result = DocPublishResult(
        document_id=doc_id,
        document_url=document_url,
        request_id=req_id,
        dry_run=dry_run,
        summary=_summary_from_payload(payload),
        raw_result=raw_result,
    )
    write_doc_index(
        Path(output_dir) / "doc_index.json",
        period_end=period_end,
        document_id=result.document_id,
        document_url=result.document_url,
        request_id=result.request_id,
        dry_run=result.dry_run,
    )
    return result


def create_mcp_client_from_settings(
    *,
    server_url: str,
    api_key: str,
) -> McpClient:
    return McpClient(server_url=server_url, api_key=api_key)
