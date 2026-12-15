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

    sanitized_path = ROOT / "data" / "processed" / "reviews_sanitized.json"
    rating_distribution: list[dict] = []
    if sanitized_path.exists():
        try:
            reviews = json.loads(sanitized_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            reviews = []
        counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
        if isinstance(reviews, list):
            for row in reviews:
                rating = row.get("rating")
                if rating is None:
                    continue
                star = int(round(float(rating)))
                if star in counts:
                    counts[star] += 1
            total = sum(counts.values()) or 1
            rating_distribution = [
                {"stars": star, "count": counts[star], "share": counts[star] / total}
                for star in (5, 4, 3, 2, 1)
            ]
            by_theme: dict[str, dict[str, int]] = {}
            for row in reviews:
                theme_id = str(row.get("theme_id") or "")
                rating = row.get("rating")
                if not theme_id or rating is None:
                    continue
                bucket = by_theme.setdefault(theme_id, {"pos": 0, "neu": 0, "neg": 0})
                value = float(rating)
                if value >= 4:
                    bucket["pos"] += 1
                elif value <= 2:
                    bucket["neg"] += 1
                else:
                    bucket["neu"] += 1
            for theme in themes:
                bucket = by_theme.get(str(theme.get("theme_id") or ""), {})
                total_theme = bucket.get("pos", 0) + bucket.get("neu", 0) + bucket.get("neg", 0)
                if total_theme:
                    theme["positive_share"] = bucket["pos"] / total_theme
                    theme["neutral_share"] = bucket["neu"] / total_theme
                    theme["negative_share"] = bucket["neg"] / total_theme

    name_by_id = {str(t.get("theme_id") or ""): str(t.get("name") or "") for t in themes}
    for quote in quotes:
        quote["theme_name"] = name_by_id.get(str(quote.get("theme_id") or ""), "")
    for action in actions:
        if not action.get("theme_name"):
            action["theme_name"] = name_by_id.get(str(action.get("theme_id") or ""), "")

    payload = {
        "title": summary.get("pulse_title") or "Groww Weekly Review Pulse",
        "period_start": summary.get("period_start"),
        "period_end": summary.get("period_end"),
        "window_weeks": summary.get("window_weeks"),
        "review_count": summary.get("review_count"),
        "average_rating": avg,
        "negative_review_count": sum(int(t.get("negative_review_count") or 0) for t in themes),
        "rating_distribution": rating_distribution,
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
