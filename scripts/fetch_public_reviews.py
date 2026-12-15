"""Fetch a public Groww Play Store review export (no store login).

Writes CSV to data/raw/groww_reviews.csv for Phase 9 end-to-end runs.
This is a one-off data acquisition helper — the pulse pipeline itself only
reads a local export file and never contacts the Play Store.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google_play_scraper import Sort, reviews

APP_ID = "com.nextbillion.groww"
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "data" / "raw" / "groww_reviews.csv"
FIELDNAMES = (
    "review_id",
    "reviewer_name",
    "user_image",
    "rating",
    "title",
    "text",
    "reviewed_at",
    "thumbs_up",
    "app_version",
)


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def fetch_recent_reviews(
    *,
    weeks: int,
    lang: str = "en",
    country: str = "in",
    page_size: int = 200,
    max_pages: int = 80,
) -> list[dict]:
    """Pull newest public reviews until the lookback window is covered."""

    cutoff = datetime.now(timezone.utc) - timedelta(weeks=weeks)
    rows: list[dict] = []
    token = None
    pages = 0

    while pages < max_pages:
        batch, token = reviews(
            APP_ID,
            lang=lang,
            country=country,
            sort=Sort.NEWEST,
            count=page_size,
            continuation_token=token,
        )
        pages += 1
        if not batch:
            break

        reached_cutoff = False
        for item in batch:
            at = item.get("at")
            if isinstance(at, datetime):
                at_utc = _as_utc(at)
                if at_utc < cutoff:
                    reached_cutoff = True
                    continue
                reviewed_at = at_utc.isoformat()
            else:
                reviewed_at = str(at) if at else ""

            rows.append(
                {
                    "review_id": item.get("reviewId") or "",
                    "reviewer_name": item.get("userName") or "",
                    "user_image": item.get("userImage") or "",
                    "rating": item.get("score"),
                    "title": "",
                    "text": item.get("content") or "",
                    "reviewed_at": reviewed_at,
                    "thumbs_up": item.get("thumbsUpCount"),
                    "app_version": item.get("reviewCreatedVersion") or "",
                }
            )

        print(f"page={pages} fetched={len(batch)} kept={len(rows)}")
        if reached_cutoff:
            break
        if token is None or getattr(token, "token", None) is None:
            break

    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch public Groww Play reviews into a local CSV export"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Output CSV path (default: {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--weeks",
        type=int,
        default=12,
        help="Keep reviews from the last N weeks (default: 12)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=80,
        help="Safety cap on Play pagination pages (default: 80)",
    )
    args = parser.parse_args(argv)

    rows = fetch_recent_reviews(weeks=args.weeks, max_pages=args.max_pages)
    if not rows:
        print("No public reviews found in the requested window.")
        return 1

    write_csv(args.out, rows)
    dates = sorted(r["reviewed_at"][:10] for r in rows if r.get("reviewed_at"))
    print(f"Wrote {len(rows)} reviews to {args.out}")
    if dates:
        print(f"Date range: {dates[0]} → {dates[-1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
