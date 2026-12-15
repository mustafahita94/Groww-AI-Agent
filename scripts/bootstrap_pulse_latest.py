"""Build output/pulse_latest.json from existing local artifacts."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"


def main() -> None:
    summary = json.loads((OUT / "run_summary.json").read_text(encoding="utf-8"))
    themes = json.loads((OUT / "theme_summary.json").read_text(encoding="utf-8"))
    body = (OUT / "weekly_pulse.md").read_text(encoding="utf-8")

    top_ids = set(summary.get("top_theme_ids") or [])
    top = [row for row in themes if row.get("theme_id") in top_ids] or themes[:3]

    avg = None
    for line in body.splitlines():
        if line.startswith("Average rating:"):
            try:
                avg = float(line.split(":", 1)[1].strip())
            except ValueError:
                avg = None

    quotes: list[dict] = []
    actions: list[dict] = []
    section = None
    for line in body.splitlines():
        stripped = line.strip()
        if stripped == "What users said":
            section = "q"
            continue
        if stripped == "Next actions":
            section = "a"
            continue
        if section == "q" and stripped.startswith("- "):
            text = stripped[2:]
            rating = 1 if "(1 star" in text else None
            quote_text = text.split(" (")[0].strip().strip('"')
            quotes.append(
                {
                    "text": quote_text,
                    "rating": rating,
                    "theme_id": "",
                    "run_id": "",
                    "source_field": "text",
                }
            )
        if section == "a" and len(stripped) > 2 and stripped[0].isdigit() and stripped[1] == ".":
            actions.append(
                {
                    "theme_id": "",
                    "theme_name": "",
                    "text": stripped[2:].strip(),
                }
            )

    payload = {
        "title": summary.get("pulse_title") or "Groww Weekly Review Pulse",
        "period_start": summary.get("period_start"),
        "period_end": summary.get("period_end"),
        "window_weeks": summary.get("window_weeks"),
        "review_count": summary.get("review_count"),
        "average_rating": avg,
        "negative_review_count": sum(int(t.get("negative_review_count") or 0) for t in themes),
        "themes": themes,
        "top_themes": top,
        "quotes": quotes[:3],
        "actions": actions[:3],
        "body": body,
        "word_count": summary.get("word_count") or 0,
        "delivery_status": summary.get("delivery_status"),
        "doc_id": summary.get("doc_id"),
        "doc_link": summary.get("doc_link"),
        "email_message_id": summary.get("email_message_id"),
    }
    path = OUT / "pulse_latest.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {path} ({payload['review_count']} reviews)")


if __name__ == "__main__":
    main()
