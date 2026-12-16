"""Previous-day bet review workflow CLI."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from my_agent.nhl_betting.constants import WORKFLOW_TIMEZONE
from my_agent.nhl_betting.reviewer import review_pending_bets
from my_agent.nhl_betting.storage import get_data_paths, load_bet_rows, save_bet_rows


def run_review_workflow(
    *,
    before_date_iso: str | None = None,
    data_dir: Path | None = None,
) -> int:
    """Evaluate all pending bets older than before_date_iso and update the CSV worksheet."""
    cutoff_date = before_date_iso or datetime.now(WORKFLOW_TIMEZONE).date().isoformat()
    paths = get_data_paths(data_dir)

    rows = load_bet_rows(paths.bets_csv)
    if not rows:
        print(f"No bet rows found in {paths.bets_csv}; nothing to review.")
        return 0

    rows, updated = review_pending_bets(rows, cutoff_date, paths.cache_dir)
    if updated:
        save_bet_rows(paths.bets_csv, rows)
        for bet in updated:
            print(
                f"Reviewed {bet.date} {bet.away_team} @ {bet.home_team} "
                f"({bet.bet_type}): {bet.win_loss} [{bet.result_detail}]"
            )
    else:
        print(f"No pending bets older than {cutoff_date} needed updates.")

    return 0


def main() -> int:
    """CLI entry point for reviewing previous-day NHL bets."""
    load_dotenv()
    parser = argparse.ArgumentParser(description="Review completed NHL bets in data/bets.csv.")
    parser.add_argument(
        "--before-date",
        help="Review pending bets dated strictly before YYYY-MM-DD (defaults to today EST).",
    )
    parser.add_argument("--data-dir", type=Path, help="Override data directory path.")
    args = parser.parse_args()
    return run_review_workflow(before_date_iso=args.before_date, data_dir=args.data_dir)


if __name__ == "__main__":
    raise SystemExit(main())
