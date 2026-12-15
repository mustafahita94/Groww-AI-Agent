"""Inspect Phase 9 local artifacts against cleaned-data acceptance checks.

Does not call Groq or MCP. Run after a successful pipeline execution.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from pulse.validate import scan_identity_patterns  # noqa: E402

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002700-\U000027BF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "]+",
    flags=re.UNICODE,
)
IDENTITY_KEYS = {
    "reviewer_name",
    "user_email",
    "email",
    "device_id",
    "user_id",
    "profile_url",
    "user_image",
    "username",
    "userName",
    "userImage",
}


def _word_count(text: str) -> int:
    """Match sanitize/compose: whitespace-split tokens."""

    cleaned = text.strip()
    return len(cleaned.split()) if cleaned else 0


def _check(name: str, ok: bool, detail: str, failures: list[str]) -> None:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}: {detail}")
    if not ok:
        failures.append(f"{name}: {detail}")


def _section_lines(pulse_text: str, start_prefix: str, end_prefixes: tuple[str, ...]) -> list[str]:
    lines = pulse_text.splitlines()
    collecting = False
    collected: list[str] = []
    for line in lines:
        lowered = line.strip().lower()
        if lowered.startswith(start_prefix.lower()):
            collecting = True
            continue
        if collecting and any(lowered.startswith(prefix.lower()) for prefix in end_prefixes):
            break
        if collecting and line.strip():
            collected.append(line.strip())
    return collected


def verify(
    *,
    processed_dir: Path,
    output_dir: Path,
) -> int:
    failures: list[str] = []

    sanitized_path = processed_dir / "reviews_sanitized.json"
    theme_path = output_dir / "theme_summary.json"
    pulse_path = output_dir / "weekly_pulse.md"
    summary_path = output_dir / "run_summary.json"
    doc_index_path = output_dir / "doc_index.json"

    # --- sanitized reviews ---
    if not sanitized_path.exists():
        _check("sanitized_exists", False, f"missing {sanitized_path}", failures)
        reviews: list[dict] = []
    else:
        reviews = json.loads(sanitized_path.read_text(encoding="utf-8"))
        _check("sanitized_exists", True, f"{len(reviews)} reviews", failures)

    identity_hits = 0
    emoji_hits = 0
    short_hits = 0
    for review in reviews:
        keys = {str(k).lower() for k in review.keys()}
        if keys & {k.lower() for k in IDENTITY_KEYS}:
            identity_hits += 1
        title = str(review.get("title") or "")
        text = str(review.get("text") or "")
        combined = f"{title} {text}".strip()
        if EMOJI_RE.search(combined):
            emoji_hits += 1
        if _word_count(combined) < 8:
            short_hits += 1
        identity_hits += len(scan_identity_patterns(combined))

    _check(
        "no_identity_fields",
        identity_hits == 0,
        f"identity/PII hits={identity_hits}",
        failures,
    )
    _check("no_emojis", emoji_hits == 0, f"emoji reviews={emoji_hits}", failures)
    _check(
        "min_eight_words",
        short_hits == 0,
        f"short reviews={short_hits}",
        failures,
    )

    # --- theme summary ---
    themes: list[dict] = []
    if not theme_path.exists():
        _check("theme_summary_exists", False, f"missing {theme_path}", failures)
    else:
        theme_payload = json.loads(theme_path.read_text(encoding="utf-8"))
        if isinstance(theme_payload, list):
            themes = theme_payload
        elif isinstance(theme_payload, dict):
            themes = (
                theme_payload.get("themes")
                or theme_payload.get("ranked_themes")
                or theme_payload.get("all_themes")
                or []
            )
        _check(
            "theme_cap",
            len(themes) <= 5,
            f"theme count={len(themes)}",
            failures,
        )

    # --- weekly pulse ---
    if not pulse_path.exists():
        _check("pulse_exists", False, f"missing {pulse_path}", failures)
        pulse_text = ""
    else:
        pulse_text = pulse_path.read_text(encoding="utf-8")
        _check("pulse_exists", True, str(pulse_path), failures)

    words = _word_count(pulse_text)
    _check("word_count", words <= 250, f"words={words}", failures)
    pulse_pii = scan_identity_patterns(pulse_text)
    _check(
        "pulse_no_pii",
        len(pulse_pii) == 0,
        f"pii hits={len(pulse_pii)}",
        failures,
    )

    quote_matches = re.findall(r'"([^"]{8,})"', pulse_text)
    _check(
        "three_quotes",
        len(quote_matches) >= 3,
        f"quoted spans={len(quote_matches)}",
        failures,
    )
    for i, quote in enumerate(quote_matches[:3], start=1):
        _check(
            f"quote_{i}_min_words",
            _word_count(quote) >= 8,
            f"words={_word_count(quote)}",
            failures,
        )

    theme_lines = _section_lines(
        pulse_text,
        "Top themes",
        ("What users said", "Next actions"),
    )
    theme_highlights = sum(
        1
        for line in theme_lines
        if re.match(r"^(\d+\.|[-*])\s+", line)
        or re.search(r"onboarding|trading|payment|mutual|reliability|kyc|sip|ipo", line, re.I)
    )
    _check(
        "top_three_themes",
        theme_highlights >= 3,
        f"highlighted themes={theme_highlights}",
        failures,
    )

    action_lines = _section_lines(pulse_text, "Next actions", ())
    action_count = sum(
        1
        for line in action_lines
        if re.match(r"^(\d+\.|[-*])\s+", line)
        or " – " in line
        or " - " in line
    )
    _check("three_actions", action_count >= 3, f"actions={action_count}", failures)

    # --- run summary ---
    if not summary_path.exists():
        _check("run_summary_exists", False, f"missing {summary_path}", failures)
    else:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        _check(
            "validation_passed",
            bool(summary.get("validation_passed") or summary.get("success")),
            f"success={summary.get('success')} validation={summary.get('validation_passed')}",
            failures,
        )
        weeks = summary.get("window_weeks")
        _check(
            "window_weeks",
            weeks is not None and 8 <= int(weeks) <= 12,
            f"weeks={weeks}",
            failures,
        )

    # --- doc index (optional but expected after Docs publish) ---
    if doc_index_path.exists():
        doc_index = json.loads(doc_index_path.read_text(encoding="utf-8"))
        _check(
            "doc_index",
            bool(doc_index.get("document_id") or doc_index.get("document_url")),
            f"url={doc_index.get('document_url')} request_id={doc_index.get('request_id')}",
            failures,
        )
    else:
        print(f"[INFO] doc_index missing at {doc_index_path} (Docs may not have run)")

    print()
    if failures:
        print(f"Phase 9 local checks FAILED ({len(failures)}):")
        for item in failures:
            print(f"  - {item}")
        return 1

    print("Phase 9 local artifact checks PASSED.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Phase 9 local artifacts")
    parser.add_argument(
        "--processed-dir",
        type=Path,
        default=ROOT / "data" / "processed",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "output",
    )
    args = parser.parse_args(argv)
    return verify(processed_dir=args.processed_dir, output_dir=args.output_dir)


if __name__ == "__main__":
    raise SystemExit(main())
