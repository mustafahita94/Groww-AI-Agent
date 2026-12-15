"""Send the validated cleaned pulse by email via MCP send_email."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlparse

from pulse.format_delivery import build_email_html, html_to_scan_text
from pulse.mcp.client import EMAIL_TOOL_NAME, McpError, SupportsMcp, new_request_id
from pulse.models import PulsePayload
from pulse.validate import scan_identity_patterns

# Bare address only — matches the hosted MCP send_email schema (no display names).
EMAIL_ADDRESS_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


class GmailDeliveryError(RuntimeError):
    """Raised when Gmail MCP delivery fails after local artifacts exist."""


@dataclass(frozen=True)
class EmailSendResult:
    message_id: str
    request_id: str
    recipient: str
    dry_run: bool
    summary: str
    raw_result: dict[str, Any]


def _as_date_text(value: date | str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    return text[:10] if text else ""


def normalize_recipient(recipient: str) -> str:
    """Require a bare email address (no display name)."""

    value = (recipient or "").strip()
    if not value:
        raise GmailDeliveryError(
            "DRAFT_RECIPIENT is required for Gmail delivery (bare email address)"
        )
    if any(ch in value for ch in "<>\"\r\n") or " " in value:
        raise GmailDeliveryError(
            "DRAFT_RECIPIENT must be a bare email address with no display name"
        )
    if not EMAIL_ADDRESS_RE.match(value):
        raise GmailDeliveryError(
            "DRAFT_RECIPIENT must be a valid bare email address "
            "(set DRAFT_RECIPIENT in .env; settings.yaml draft_recipient is a placeholder only)"
        )
    return value


def build_email_subject(pulse: PulsePayload, *, title_prefix: str) -> str:
    period_end = _as_date_text(pulse.period_end)
    return f"{title_prefix} — {period_end}".strip(" —")


def build_email_body(
    pulse: PulsePayload,
    *,
    doc_link: str | None = None,
    title_prefix: str = "Groww Weekly Review Pulse",
) -> str:
    """Build a scannable HTML email from the cleaned pulse and optional Doc link."""

    body = (pulse.body or "").strip()
    link = (doc_link or "").strip() or None
    if not body and not link:
        raise GmailDeliveryError(
            "Email body is empty; need cleaned pulse text and/or a Doc link"
        )

    if link:
        parsed = urlparse(link)
        if parsed.scheme not in {"http", "https"}:
            raise GmailDeliveryError("Doc link must be an http(s) URL")

    return build_email_html(pulse, doc_link=link, title_prefix=title_prefix)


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


def _message_id_from_payload(payload: dict[str, Any], *, dry_run: bool) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    for key in ("message_id", "messageId", "id"):
        if isinstance(data, dict):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    if dry_run:
        return "dry-run"
    return ""


def _summary_from_payload(payload: dict[str, Any]) -> str:
    summary = payload.get("summary")
    if isinstance(summary, str) and summary.strip():
        return summary.strip()
    status = payload.get("status")
    if isinstance(status, str) and status.strip():
        return status.strip()
    return "send_email completed"


def send_pulse_email(
    pulse: PulsePayload,
    *,
    recipient: str,
    title_prefix: str,
    client: SupportsMcp,
    doc_link: str | None = None,
    require_doc_link: bool = False,
    dry_run: bool = False,
    request_id: str | None = None,
) -> EmailSendResult:
    """Send the validated cleaned pulse through MCP ``send_email``."""

    to_address = normalize_recipient(recipient)
    link = (doc_link or "").strip() or None
    if require_doc_link and not link:
        raise GmailDeliveryError(
            "Doc link is required for this email send but Docs delivery did not produce one"
        )

    subject = build_email_subject(pulse, title_prefix=title_prefix)
    body = build_email_body(pulse, doc_link=link, title_prefix=title_prefix)

    # Privacy scan covers cleaned note text only; allow the intentional Doc URL.
    scan_text = html_to_scan_text(body)
    if link:
        scan_text = scan_text.replace(link, "")
    identity_hits = scan_identity_patterns(scan_text)
    if identity_hits:
        raise GmailDeliveryError(
            "Email body failed privacy scan before MCP call: "
            + ", ".join(sorted(set(identity_hits)))
        )

    # Unique per send so payload changes (new week window / body) do not hit
    # MCP IDEMPOTENCY_CONFLICT against an earlier pulse-email-{date} key.
    req_id = request_id or new_request_id("pulse-email")

    try:
        client.require_tool(EMAIL_TOOL_NAME)
        raw_result = client.call_tool(
            EMAIL_TOOL_NAME,
            {
                "request_id": req_id,
                "to": [to_address],
                "subject": subject,
                "body": body,
                "body_format": "html",
                "dry_run": dry_run,
            },
        )
    except McpError as exc:
        raise GmailDeliveryError(str(exc)) from exc

    payload = _extract_tool_payload(raw_result)
    status = payload.get("status")
    if status == "failed":
        error = payload.get("error") or {}
        message = error.get("message") if isinstance(error, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        if not message and isinstance(error, str):
            message = error
        detail = message or "send_email failed"
        if code:
            detail = f"{code}: {detail}"
        raise GmailDeliveryError(detail)

    message_id = _message_id_from_payload(payload, dry_run=dry_run)
    if not message_id and not dry_run:
        raise GmailDeliveryError("send_email returned no message_id")

    return EmailSendResult(
        message_id=message_id or "dry-run",
        request_id=req_id,
        recipient=to_address,
        dry_run=dry_run,
        summary=_summary_from_payload(payload),
        raw_result=raw_result,
    )
