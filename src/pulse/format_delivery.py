"""Scannable formatting for Docs (append_and_format) and Gmail (HTML)."""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any

from pulse.models import PulsePayload

SECTION_HEADERS = ("Top themes", "What users said", "Next actions")

FONT = "Arial"
# Groww brand palette (aligned with the HTML email)
COLOR_TITLE = "#171D19"
COLOR_SECTION = "#006B47"
COLOR_MUTED = "#6E7A71"
COLOR_BODY = "#1F2937"
COLOR_QUOTE = "#374151"
COLOR_ACCENT = "#006B47"
COLOR_OWNER = "#456A56"

THEME_METRICS_RE = re.compile(
    r"^(?P<count>\d+)\s+reviews?\s+\((?P<share>\d+(?:\.\d+)?)%\)\.\s*(?P<insight>.*)$",
    re.IGNORECASE,
)
QUOTE_RE = re.compile(
    r'^["“]?(?P<quote>.+?)["”]?\s*\((?P<rating>\d+)\s*stars?\)\s*$',
    re.IGNORECASE,
)
OWNER_RE = re.compile(
    r"^(?P<owner>Product|Growth|Support|Engineering|Design|Ops)\s*:\s*(?P<action>.+)$",
    re.IGNORECASE,
)

BASE_TEXT = {
    "font_family": FONT,
    "font_size_pt": 11,
    "foreground_color": COLOR_BODY,
}
MUTED_TEXT = {
    "font_family": FONT,
    "font_size_pt": 10,
    "foreground_color": COLOR_MUTED,
}
TITLE_TEXT = {
    "bold": True,
    "font_family": FONT,
    "font_size_pt": 18,
    "foreground_color": COLOR_TITLE,
}
TITLE_PARAGRAPH = {"named_style_type": "HEADING_1"}
SECTION_TEXT = {
    "bold": True,
    "font_family": FONT,
    "font_size_pt": 13,
    "foreground_color": COLOR_SECTION,
}
SECTION_PARAGRAPH = {"named_style_type": "HEADING_2"}
BOLD_BODY = {
    "bold": True,
    "font_family": FONT,
    "font_size_pt": 11,
    "foreground_color": COLOR_TITLE,
}
QUOTE_TEXT = {
    "italic": True,
    "font_family": FONT,
    "font_size_pt": 11,
    "foreground_color": COLOR_QUOTE,
}
OWNER_TEXT = {
    "bold": True,
    "font_family": FONT,
    "font_size_pt": 10,
    "foreground_color": COLOR_OWNER,
}


def utf16_len(text: str) -> int:
    """Google Docs offsets are UTF-16 code units."""

    return len(text.encode("utf-16-le")) // 2


def _as_date_text(value: date | str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()[:10]


class _DocsBuilder:
    """Accumulate Docs text and formatting with tracked UTF-16 offsets."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.formatting: list[dict[str, Any]] = []
        self._offset = 0

    def _style(
        self,
        start: int,
        end: int,
        *,
        text_style: dict[str, Any] | None = None,
        paragraph_style: dict[str, Any] | None = None,
    ) -> None:
        if start >= end:
            return
        item: dict[str, Any] = {
            "target": {
                "type": "appended_range",
                "start_offset": start,
                "end_offset": end,
            }
        }
        if text_style:
            item["text_style"] = text_style
        if paragraph_style:
            item["paragraph_style"] = paragraph_style
        self.formatting.append(item)

    def add_paragraph(
        self,
        text: str,
        *,
        text_style: dict[str, Any] | None = None,
        paragraph_style: dict[str, Any] | None = None,
        blank_after: int = 1,
    ) -> None:
        start = self._offset
        self.parts.append(text)
        self._offset += utf16_len(text)
        end = self._offset
        self.parts.append("\n")
        self._offset += 1
        for _ in range(max(0, blank_after - 1)):
            self.parts.append("\n")
            self._offset += 1
        self._style(
            start,
            end,
            text_style=text_style,
            paragraph_style=paragraph_style or {"named_style_type": "NORMAL_TEXT"},
        )

    def add_runs(
        self,
        runs: list[tuple[str, dict[str, Any] | None]],
        *,
        blank_after: int = 1,
    ) -> None:
        para_start = self._offset
        for text, style in runs:
            if not text:
                continue
            start = self._offset
            self.parts.append(text)
            self._offset += utf16_len(text)
            end = self._offset
            if style:
                self._style(start, end, text_style=style)
        para_end = self._offset
        self.parts.append("\n")
        self._offset += 1
        for _ in range(max(0, blank_after - 1)):
            self.parts.append("\n")
            self._offset += 1
        self._style(
            para_start,
            para_end,
            paragraph_style={"named_style_type": "NORMAL_TEXT"},
        )

    def text(self) -> str:
        return "".join(self.parts)


def _parse_pulse_sections(body: str, title_prefix: str) -> dict[str, Any]:
    lines = [line.rstrip() for line in body.splitlines()]
    meta_keys = ("Period:", "Reviews analyzed:", "Average rating:")
    title_line = ""
    meta_lines: list[str] = []
    sections: dict[str, list[str]] = {name: [] for name in SECTION_HEADERS}
    current: str | None = None

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped == title_prefix or stripped.startswith("Groww Weekly Review Pulse"):
            if not title_line:
                title_line = stripped
            continue
        if any(stripped.startswith(key) for key in meta_keys):
            meta_lines.append(stripped)
            continue
        if stripped in SECTION_HEADERS:
            current = stripped
            continue
        if current:
            sections[current].append(stripped)

    return {
        "title_line": title_line,
        "meta_lines": meta_lines,
        "sections": sections,
    }


def _meta_map(meta_lines: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for meta in meta_lines:
        if ":" not in meta:
            continue
        label, value = meta.split(":", 1)
        values[label.strip().lower()] = value.strip()
    return values


def _split_theme_item(item: str) -> tuple[str, str]:
    text = re.sub(r"^\d+\.\s+", "", item.strip())
    if " — " in text:
        name, rest = text.split(" — ", 1)
        return name.strip(), rest.strip()
    if " - " in text:
        name, rest = text.split(" - ", 1)
        return name.strip(), rest.strip()
    return text, ""


def _theme_metrics_and_insight(rest: str, theme_name: str) -> tuple[str, str]:
    del theme_name  # kept for call-site clarity; insight stays verbatim for grammar
    match = THEME_METRICS_RE.match(rest.strip())
    if match:
        metrics = f"{match.group('count')} reviews · {match.group('share')}% of analyzed set"
        insight = match.group("insight").strip()
    else:
        metrics = ""
        insight = rest.strip()
    return metrics, insight


def _parse_quote(item: str) -> tuple[str, str]:
    text = re.sub(r"^[-*]\s+", "", item.strip())
    match = QUOTE_RE.match(text)
    if match:
        quote = match.group("quote").strip().strip('"“”')
        rating = match.group("rating")
        return quote, f"{rating}★"
    return text.strip('"“”'), ""


def _parse_action(item: str) -> tuple[str, str, str]:
    text = re.sub(r"^\d+\.\s+", "", item.strip())
    theme = ""
    remainder = text
    for sep in (" — ", " – ", ": "):
        if sep in text:
            left, right = text.split(sep, 1)
            if len(left) <= 80:
                theme = left.strip()
                remainder = right.strip()
                break

    owner_match = OWNER_RE.match(remainder)
    if owner_match:
        return theme, owner_match.group("owner").title(), owner_match.group("action").strip()

    # Second pass: "Theme: Owner: action"
    if theme and ": " in remainder:
        maybe_owner, maybe_action = remainder.split(": ", 1)
        if OWNER_RE.match(f"{maybe_owner}: {maybe_action}"):
            return theme, maybe_owner.title(), maybe_action.strip()

    return theme, "", remainder


def build_docs_append_text(
    pulse: PulsePayload,
    *,
    title_prefix: str,
) -> str:
    text, _ = build_docs_report(pulse, title_prefix=title_prefix)
    return text


def build_docs_report(
    pulse: PulsePayload,
    *,
    title_prefix: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Build a compact professional Docs report with formatting instructions."""

    period_end = _as_date_text(pulse.period_end) or "unknown"
    heading = f"{title_prefix} — {period_end}".strip(" —")

    body = (pulse.body or "").strip()
    if not body:
        raise ValueError("Validated pulse body is empty; refusing Docs delivery")
    parsed = _parse_pulse_sections(body, title_prefix)

    meta_lines = list(parsed["meta_lines"])
    if not meta_lines:
        if pulse.period_start and pulse.period_end:
            meta_lines.append(
                f"Period: {_as_date_text(pulse.period_start)} to {_as_date_text(pulse.period_end)}"
            )
        if pulse.review_count:
            meta_lines.append(f"Reviews analyzed: {pulse.review_count}")
        if pulse.average_rating:
            meta_lines.append(f"Average rating: {pulse.average_rating:.1f}")

    meta = _meta_map(meta_lines)
    builder = _DocsBuilder()

    # Breathing room from previous week content.
    builder.add_paragraph("", text_style=MUTED_TEXT, blank_after=1)

    # Title uses HEADING_1 so Docs shows clear hierarchy (not plain body text).
    builder.add_paragraph(
        heading,
        text_style=TITLE_TEXT,
        paragraph_style=TITLE_PARAGRAPH,
        blank_after=1,
    )

    # Compact KPI strip (same fields the email meta table shows).
    summary_bits: list[str] = []
    if meta.get("period"):
        summary_bits.append(f"Period  {meta['period']}")
    if meta.get("reviews analyzed"):
        summary_bits.append(f"Reviews  {meta['reviews analyzed']}")
    if meta.get("average rating"):
        rating = meta["average rating"]
        if not str(rating).endswith("★"):
            rating = f"{rating}★"
        summary_bits.append(f"Avg rating  {rating}")
    if summary_bits:
        builder.add_paragraph("   |   ".join(summary_bits), text_style=MUTED_TEXT, blank_after=2)

    def _section(label: str) -> None:
        builder.add_paragraph(
            label,
            text_style=SECTION_TEXT,
            paragraph_style=SECTION_PARAGRAPH,
            blank_after=1,
        )

    # Themes
    theme_items = parsed["sections"].get("Top themes") or []
    if theme_items:
        _section("Top themes")
        for index, item in enumerate(theme_items, start=1):
            name, rest = _split_theme_item(item)
            builder.add_paragraph(f"{index}.  {name}", text_style=BOLD_BODY, blank_after=0)
            if rest:
                metrics, insight = _theme_metrics_and_insight(rest, name)
                if metrics:
                    builder.add_paragraph(metrics, text_style=MUTED_TEXT, blank_after=0)
                if insight:
                    builder.add_paragraph(insight, text_style=BASE_TEXT, blank_after=2)
            else:
                builder.add_paragraph("", text_style=MUTED_TEXT, blank_after=1)

    # Quotes
    quote_items = parsed["sections"].get("What users said") or []
    if quote_items:
        _section("What users said")
        for item in quote_items:
            quote, rating = _parse_quote(item)
            builder.add_paragraph(f"“{quote}”", text_style=QUOTE_TEXT, blank_after=0)
            if rating:
                builder.add_paragraph(f"Rating  {rating}", text_style=MUTED_TEXT, blank_after=2)
            else:
                builder.add_paragraph("", text_style=MUTED_TEXT, blank_after=1)

    # Actions
    action_items = parsed["sections"].get("Next actions") or []
    if action_items:
        _section("Next actions")
        for index, item in enumerate(action_items, start=1):
            theme, owner, action = _parse_action(item)
            runs: list[tuple[str, dict[str, Any] | None]] = [
                (f"{index}.  ", BOLD_BODY),
            ]
            if owner:
                runs.append((f"{owner.upper()}  ·  ", OWNER_TEXT))
            runs.append((action, BASE_TEXT))
            builder.add_runs(runs, blank_after=0)
            if theme:
                builder.add_paragraph(f"Theme  ·  {theme}", text_style=MUTED_TEXT, blank_after=2)
            else:
                builder.add_paragraph("", text_style=MUTED_TEXT, blank_after=1)

    # Final spacer so the next weekly append does not collide.
    builder.add_paragraph("", text_style=MUTED_TEXT, blank_after=2)

    text = builder.text()
    if not text.strip():
        raise ValueError("Validated pulse body is empty; refusing Docs delivery")
    return text, builder.formatting


def _email_theme_item(item: str) -> str:
    name, rest = _split_theme_item(item)
    metrics, insight = _theme_metrics_and_insight(rest, name) if rest else ("", "")
    blocks = [
        f'<div style="font-weight:700;color:#171D19;margin:0 0 4px;">'
        f"{html.escape(name)}</div>"
    ]
    if metrics:
        blocks.append(
            f'<div style="font-size:12px;color:#6E7A71;margin:0 0 6px;">'
            f"{html.escape(metrics)}</div>"
        )
    if insight:
        blocks.append(
            f'<div style="font-size:14px;line-height:1.5;color:#1F2937;">'
            f"{html.escape(insight)}</div>"
        )
    return "".join(blocks)


def _email_quote_item(item: str) -> str:
    quote, rating = _parse_quote(item)
    rating_html = (
        f'<div style="font-size:12px;color:#BA1A1A;font-weight:600;margin:6px 0 0;">'
        f"Rating {html.escape(rating)}</div>"
        if rating
        else ""
    )
    return (
        f'<div style="font-size:14px;line-height:1.55;color:#374151;font-style:italic;">'
        f"“{html.escape(quote)}”</div>{rating_html}"
    )


def _email_action_item(item: str) -> str:
    theme, owner, action = _parse_action(item)
    owner_html = (
        f'<span style="display:inline-block;padding:2px 8px;border-radius:999px;'
        f'background:#C0E9CF;color:#456A56;font-size:11px;font-weight:700;'
        f'margin:0 8px 6px 0;">{html.escape(owner)}</span>'
        if owner
        else ""
    )
    theme_html = (
        f'<div style="font-size:12px;color:#6E7A71;margin:6px 0 0;">'
        f"Theme: {html.escape(theme)}</div>"
        if theme
        else ""
    )
    return (
        f"{owner_html}"
        f'<div style="font-size:14px;line-height:1.5;color:#1F2937;">'
        f"{html.escape(action)}</div>{theme_html}"
    )


def build_email_html(
    pulse: PulsePayload,
    *,
    doc_link: str | None = None,
    title_prefix: str = "Groww Weekly Review Pulse",
) -> str:
    """Render a scannable HTML email from the cleaned pulse."""

    body = (pulse.body or "").strip()
    period_end = _as_date_text(pulse.period_end)
    heading = f"{title_prefix} — {period_end}".strip(" —")
    parsed = _parse_pulse_sections(body, title_prefix) if body else {
        "title_line": "",
        "meta_lines": [],
        "sections": {name: [] for name in SECTION_HEADERS},
    }

    parts: list[str] = [
        "<!DOCTYPE html>",
        '<html><head><meta charset="utf-8"></head>',
        '<body style="margin:0;padding:0;background:#F5FBF4;'
        'font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#171D19;">',
        '<div style="max-width:640px;margin:24px auto;padding:0;'
        'background:#ffffff;border:1px solid #BDCAC0;border-radius:12px;'
        'overflow:hidden;">',
        '<div style="background:#006B47;padding:18px 28px;">'
        '<div style="font-size:13px;letter-spacing:0.04em;text-transform:uppercase;'
        'color:#71DBA6;font-weight:700;margin:0 0 6px;">Groww · Weekly Review Pulse</div>'
        f'<h1 style="margin:0;font-size:22px;line-height:1.3;color:#FFFFFF;">'
        f"{html.escape(heading)}</h1></div>",
        '<div style="padding:24px 28px 28px;">',
    ]

    meta_lines = parsed["meta_lines"]
    if meta_lines:
        parts.append(
            '<table style="width:100%;border-collapse:collapse;margin:0 0 22px;'
            'background:#F0F5EF;border-radius:8px;">'
        )
        for meta in meta_lines:
            if ":" in meta:
                label, value = meta.split(":", 1)
                parts.append(
                    "<tr>"
                    f'<td style="padding:10px 14px;color:#3E4942;font-size:13px;'
                    f'white-space:nowrap;">{html.escape(label.strip())}</td>'
                    f'<td style="padding:10px 14px;font-size:13px;font-weight:700;'
                    f'color:#171D19;text-align:right;">'
                    f"{html.escape(value.strip())}</td>"
                    "</tr>"
                )
        parts.append("</table>")

    section_renderers = {
        "Top themes": ("Top themes", _email_theme_item),
        "What users said": ("What users said", _email_quote_item),
        "Next actions": ("Next actions", _email_action_item),
    }
    for key, (label, renderer) in section_renderers.items():
        items = parsed["sections"].get(key) or []
        if not items:
            continue
        parts.append(
            f'<h2 style="margin:8px 0 12px;font-size:16px;border-bottom:2px solid #C0E9CF;'
            f'padding-bottom:8px;color:#006B47;">{html.escape(label)}</h2>'
        )
        for item in items:
            parts.append(
                '<div style="margin:0 0 14px;padding:12px 14px;background:#F5FBF4;'
                'border:1px solid #EAEFE9;border-radius:8px;">'
                f"{renderer(item)}</div>"
            )

    link = (doc_link or "").strip()
    if link:
        safe_link = html.escape(link, quote=True)
        parts.append(
            '<p style="margin:20px 0 0;padding-top:16px;border-top:1px solid #BDCAC0;'
            'font-size:14px;">'
            f'<a href="{safe_link}" style="color:#006B47;font-weight:700;'
            'text-decoration:none;">Open the Google Doc →</a></p>'
        )

    parts.extend(["</div>", "</div>", "</body></html>"])
    return "\n".join(parts)


def html_to_scan_text(html_body: str) -> str:
    """Strip tags for privacy scanning."""

    no_tags = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html_body)
    no_tags = re.sub(r"(?s)<[^>]+>", " ", no_tags)
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()
