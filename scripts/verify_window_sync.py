"""End-to-end check: 2w / 4w / 8w windows produce matching, increasing review counts.

Uses the committed demo CSV (same source Render falls back to) so hosted and
local results stay comparable. Does not call Groq — window + ingest only.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pulse.ingest import load_reviews
from pulse.sanitize import sanitize_reviews
from pulse.window import filter_window, prefilter_raw_reviews, resolve_period

DEMO = ROOT / "data" / "fixtures" / "groww_reviews_demo.csv"
RAW = ROOT / "data" / "raw" / "groww_reviews.csv"


def _export() -> Path:
    if RAW.exists():
        return RAW
    if DEMO.exists():
        return DEMO
    raise SystemExit("No review export found (data/raw or data/fixtures demo)")


def count_for_weeks(export: Path, weeks: int, run_date: date) -> tuple[int, int, date, date]:
    period_start = run_date - timedelta(weeks=weeks)
    period_end = run_date
    start, end, window_weeks, custom = resolve_period(
        period_start=period_start,
        period_end=period_end,
        run_date=run_date,
    )
    assert custom is True
    assert window_weeks == weeks, f"expected {weeks} wks, got {window_weeks}"

    raw = load_reviews(export)
    in_window, _ = prefilter_raw_reviews(raw, start, end)
    sanitized = sanitize_reviews(in_window)
    windowed = filter_window(
        sanitized,
        period_start=start,
        period_end=end,
        run_date=run_date,
    )
    assert windowed.window_weeks == weeks
    return len(in_window), len(windowed.reviews), start, end


def main() -> int:
    export = _export()
    run_date = date(2026, 12, 15)
    print(f"export={export}")
    print(f"run_date={run_date}")

    results: dict[int, int] = {}
    for weeks in (2, 4, 8):
        raw_n, kept, start, end = count_for_weeks(export, weeks, run_date)
        results[weeks] = kept
        print(
            f"{weeks}w: period {start} → {end} | raw_in_window={raw_n} | "
            f"analyzed={kept}"
        )

    if not (results[2] < results[4] < results[8]):
        print(
            "FAIL: analyzed counts must increase with window "
            f"(2w={results[2]}, 4w={results[4]}, 8w={results[8]})"
        )
        return 1

    print("OK: window labels and review counts stay in sync (2w < 4w < 8w)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
