"""Daily NHL matchup scraping, worksheet logging, email, and HTML publishing workflow.

Big-picture role:
    Main daily orchestrator (`nhl-daily`) run after `nhl-review` in `.github/workflows/
    daily-nhl-betting.yml`. Enforces one-run-per-day via `run_history.json`, appends new
    bets to `data/bets.csv` (read by `packages/agent`), renders plain-text + GitHub Pages
    HTML reports, and publishes to macOS Apple Notes and/or SMTP email.

Dependencies:
    - Internal: `nhl_betting.{constants,html_report,notes,scraper,storage}`.
    - Wrapper script: `scripts/run_daily_scrape.py`.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

from nhl_betting.constants import WORKFLOW_TIMEZONE
from nhl_betting.html_report import write_daily_report_html
from nhl_betting.notes import (
    EmailConfig,
    format_daily_report,
    send_daily_email,
    update_apple_note,
)
from nhl_betting.scraper import scrape_daily_matchups
from nhl_betting.storage import (
    BetRow,
    append_unique_bets,
    cleanup_previous_reports,
    get_data_paths,
    has_completed_daily_scrape,
    load_bet_rows,
    record_daily_run,
)


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _yesterday_reviewed_bets(bets_csv: Path, date_iso: str) -> list[BetRow]:
    yesterday_iso = (datetime.fromisoformat(date_iso).date() - timedelta(days=1)).isoformat()
    return [
        row
        for row in load_bet_rows(bets_csv)
        if row.date == yesterday_iso and row.win_loss != "PENDING"
    ]


def run_daily_workflow(
    *,
    date_iso: str | None = None,
    data_dir: Path | None = None,
    from_cache: bool = False,
    force_refresh: bool = False,
    skip_note: bool = False,
    send_email: bool = False,
    email_config: EmailConfig | None = None,
) -> int:
    """Execute the daily scrape, worksheet update, and configured publishing steps."""
    target_date = date_iso or datetime.now(WORKFLOW_TIMEZONE).date().isoformat()
    paths = get_data_paths(data_dir)

    if (
        has_completed_daily_scrape(paths.run_history_json, target_date)
        and not from_cache
        and not force_refresh
    ):
        print(
            f"Daily scrape already completed for {target_date}. "
            "Skipping network requests to avoid duplicate scraping."
        )
        return 0

    def _offline_cache_only(url: str) -> str:
        raise RuntimeError(f"Offline --from-cache mode cannot fetch uncached URL: {url}")

    analyses = scrape_daily_matchups(
        target_date,
        paths.daily_cache_dir(target_date),
        use_cache=True,
        fetcher=_offline_cache_only if from_cache else None,
    )

    new_bets: list[BetRow] = []
    for matchup in analyses:
        new_bets.extend(matchup.to_bet_rows())

    bets_added = append_unique_bets(paths.bets_csv, new_bets)
    reviewed_yesterday = _yesterday_reviewed_bets(paths.bets_csv, target_date)
    report_text, note_html = format_daily_report(target_date, analyses, reviewed_yesterday)

    report_path = paths.report_file(target_date)
    report_path.write_text(report_text, encoding="utf-8")
    html_latest_path, html_dated_path = write_daily_report_html(
        paths, target_date, analyses, reviewed_yesterday
    )
    removed_reports = cleanup_previous_reports(paths.reports_dir, report_path)

    note_updated = False
    if not skip_note:
        if sys.platform != "darwin":
            raise RuntimeError(
                "Apple Notes integration requires macOS; pass --skip-note for cloud execution."
            )
        update_apple_note(note_html)
        note_updated = True

    email_sent = False
    if send_email:
        send_daily_email(
            target_date,
            report_text,
            note_html,
            config=email_config,
            csv_path=paths.bets_csv if paths.bets_csv.is_file() else None,
        )
        email_sent = True

    record_daily_run(
        paths.run_history_json,
        target_date,
        matchup_count=len(analyses),
        bets_added=bets_added,
        note_updated=note_updated,
        email_sent=email_sent,
    )

    cleanup_note = f" Deleted {len(removed_reports)} previous report(s)." if removed_reports else ""
    email_note = " Email published." if email_sent else ""
    print(
        f"Completed {target_date}: {len(analyses)} matchups parsed, "
        f"{bets_added} bet rows added to {paths.bets_csv}, "
        f"report saved to {report_path}, {html_latest_path}, and {html_dated_path}."
        f"{cleanup_note}{email_note}"
    )
    return 0


def main() -> int:
    """CLI entry point for the daily NHL betting scraper."""
    load_dotenv()
    parser = argparse.ArgumentParser(description="Run the daily NHL betting workflow.")
    parser.add_argument("--date", help="Target date in YYYY-MM-DD (defaults to today EST).")
    parser.add_argument("--data-dir", type=Path, help="Override data directory path.")
    parser.add_argument(
        "--from-cache",
        action="store_true",
        help="Re-run using cached HTML only (zero network requests).",
    )
    parser.add_argument(
        "--force-refresh",
        action="store_true",
        help="Re-scrape and republish a date already marked as completed.",
    )
    parser.add_argument(
        "--skip-note",
        action="store_true",
        help="Skip updating Apple Notes (recommended for cloud/Linux execution).",
    )
    parser.add_argument(
        "--send-email",
        action="store_true",
        help="Publish the daily report via SMTP email (or set NHL_EMAIL_ENABLED=true).",
    )
    args = parser.parse_args()
    return run_daily_workflow(
        date_iso=args.date,
        data_dir=args.data_dir,
        from_cache=args.from_cache,
        force_refresh=args.force_refresh,
        skip_note=args.skip_note,
        send_email=args.send_email or _env_flag("NHL_EMAIL_ENABLED"),
    )


if __name__ == "__main__":
    raise SystemExit(main())
