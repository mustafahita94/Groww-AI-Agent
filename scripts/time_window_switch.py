"""Time the expensive stages for a 2w vs 4w switch."""

from __future__ import annotations

import time
from datetime import date
from pathlib import Path

from pulse.cluster import assign_themes
from pulse.config import load_config
from pulse.ingest import load_reviews
from pulse.quotes import select_quotes
from pulse.rank import rank_themes
from pulse.sanitize import sanitize_reviews
from pulse.window import filter_window, prefilter_raw_reviews, resolve_period


class StubClient:
    def chat(self, messages, *, temperature=0.2, max_tokens=700):  # noqa: ANN001
        return (
            '{"insights":["KYC delays remain the top friction for new users this period."],'
            '"actions":['
            '{"theme_id":"onboarding_kyc","theme_name":"Onboarding and KYC",'
            '"text":"Product: Ship clearer KYC status and retry paths in the app."},'
            '{"theme_id":"trading_orders","theme_name":"Trading, orders, and market data",'
            '"text":"Product: Fix order latency and chart lag on peak market hours."},'
            '{"theme_id":"app_support","theme_name":"App reliability, UX, and support",'
            '"text":"Support: Publish outage status and faster refund paths for crashes."}'
            "]}"
        )


def time_stage(label: str, fn):  # noqa: ANN001
    t0 = time.perf_counter()
    result = fn()
    elapsed = time.perf_counter() - t0
    print(f"{label:28s} {elapsed:7.2f}s")
    return result, elapsed


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    export = root / "data" / "raw" / "groww_reviews.csv"
    if not export.exists():
        export = root / "data" / "fixtures" / "groww_reviews_demo.csv"
    print("export:", export)

    config = load_config(project_root=root)
    raw, _ = time_stage("ingest", lambda: load_reviews(export))

    for weeks, start, end in (
        (2, date(2026, 12, 1), date(2026, 12, 15)),
        (4, date(2026, 11, 17), date(2026, 12, 15)),
    ):
        print(f"\n=== {weeks}w {start} → {end} ===")
        kept, dropped = prefilter_raw_reviews(raw, start, end)
        print(f"prefilter kept={len(kept)} dropped={dropped}")
        sanitized, _ = time_stage("sanitize", lambda: sanitize_reviews(kept))
        windowed, _ = time_stage(
            "window",
            lambda: filter_window(sanitized, period_start=start, period_end=end),
        )
        themed, _ = time_stage(
            "cluster",
            lambda: assign_themes(windowed.reviews, config.themes),
        )
        ranked, _ = time_stage(
            "rank",
            lambda: rank_themes(
                themed,
                config.themes,
                period_end=end,
                top_n=config.settings.top_themes,
            ),
        )
        quotes, _ = time_stage(
            "quotes",
            lambda: select_quotes(
                themed,
                ranked.top_themes,
                quote_count=config.settings.quote_count,
            ),
        )
        print(f"reviews_in_window={len(themed)} themes={len(ranked.ranked_themes)}")


if __name__ == "__main__":
    main()
