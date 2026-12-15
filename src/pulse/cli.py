"""Command-line entry for the weekly review pulse."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from pulse.config import MAX_WINDOW_WEEKS, MIN_WINDOW_WEEKS, PROJECT_ROOT
from pulse.models import RunResult
from pulse.pipeline import run_pipeline


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulse",
        description="Groww Weekly Review Pulse — public export to cleaned local note",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run the weekly analysis pipeline")
    run_parser.add_argument(
        "--export",
        type=str,
        default=None,
        help="Path to the public Groww review export (CSV or JSON)",
    )
    run_parser.add_argument(
        "--weeks",
        type=int,
        default=10,
        help=f"Analysis window in weeks ({MIN_WINDOW_WEEKS}-{MAX_WINDOW_WEEKS}, default 10)",
    )
    run_parser.add_argument(
        "--run-date",
        type=str,
        default=None,
        help="Optional ISO run date (YYYY-MM-DD). Defaults to today.",
    )
    run_parser.add_argument(
        "--period-start",
        type=str,
        default=None,
        help="Optional custom range start (YYYY-MM-DD). Requires --period-end.",
    )
    run_parser.add_argument(
        "--period-end",
        type=str,
        default=None,
        help="Optional custom range end (YYYY-MM-DD). Requires --period-start.",
    )
    run_parser.add_argument(
        "--publish-docs",
        action="store_true",
        help="After validation, append the pulse to Google Docs via the hosted MCP server",
    )
    run_parser.add_argument(
        "--docs-dry-run",
        action="store_true",
        help="With --publish-docs, call update_google_doc with dry_run=true",
    )
    run_parser.add_argument(
        "--send-email",
        action="store_true",
        help="After validation, email the pulse (and Doc link when available) via send_email",
    )
    run_parser.add_argument(
        "--gmail-dry-run",
        action="store_true",
        help="With --send-email, call send_email with dry_run=true",
    )
    return parser


def _parse_iso_date(value: str | None, flag: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"Invalid {flag}: {value}. Use YYYY-MM-DD.") from exc


def format_result(result: RunResult) -> str:
    extra_lines: list[str] = []
    if result.doc_link:
        extra_lines.append(f"Doc link: {result.doc_link}")
    elif result.doc_id:
        extra_lines.append(f"Doc id: {result.doc_id}")
    if result.draft_id:
        extra_lines.append(f"Email message id: {result.draft_id}")
    extra = ("\n" + "\n".join(extra_lines)) if extra_lines else ""

    if result.success:
        path = result.pulse_path or "(unknown pulse path)"
        return (
            f"Success: weekly pulse written to {path}\n"
            f"Reviews analyzed: {result.review_count}\n"
            f"Validation: passed\n"
            f"Delivery: {result.delivery_status}"
            f"{extra}"
        )
    local_note = ""
    if result.pulse_path and result.stage in {"docs", "gmail"}:
        local_note = f"\nLocal pulse kept at: {result.pulse_path}"
    return (
        f"Failed at stage '{result.stage}': {result.reason}\n"
        f"Reviews analyzed: {result.review_count}\n"
        f"Validation: {'passed' if result.validation_passed else 'failed'}\n"
        f"Delivery: {result.delivery_status}"
        f"{extra}{local_note}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command != "run":
        parser.error(f"Unknown command: {args.command}")

    has_start = bool(args.period_start)
    has_end = bool(args.period_end)
    if has_start != has_end:
        print(
            "Error: provide both --period-start and --period-end for a custom range",
            file=sys.stderr,
        )
        return 2

    custom = has_start and has_end
    if not custom and (
        args.weeks < MIN_WINDOW_WEEKS or args.weeks > MAX_WINDOW_WEEKS
    ):
        print(
            f"Error: --weeks must be between {MIN_WINDOW_WEEKS} and {MAX_WINDOW_WEEKS}",
            file=sys.stderr,
        )
        return 2

    export = args.export
    if export is None:
        export = str(PROJECT_ROOT / "data" / "raw" / "groww_reviews.csv")

    result = run_pipeline(
        export_path=export,
        weeks=None if custom else args.weeks,
        run_date=_parse_iso_date(args.run_date, "--run-date"),
        period_start=_parse_iso_date(args.period_start, "--period-start"),
        period_end=_parse_iso_date(args.period_end, "--period-end"),
        project_root=PROJECT_ROOT,
        enable_docs=bool(args.publish_docs),
        enable_gmail=bool(args.send_email),
        docs_dry_run=bool(args.docs_dry_run),
        gmail_dry_run=bool(args.gmail_dry_run),
    )
    print(format_result(result))
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
