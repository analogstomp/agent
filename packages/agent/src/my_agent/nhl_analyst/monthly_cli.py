"""CLI entry point for the monthly NHL Analyst agent."""

from __future__ import annotations

import argparse
from pathlib import Path

from dotenv import load_dotenv

from my_agent.nhl_analyst.cli import _resolve_default_data_root
from my_agent.nhl_analyst.monthly import run_monthly_analysis


def main() -> int:
    """Run the monthly NHL Analyst agent from the command line."""
    load_dotenv()
    default_data = _resolve_default_data_root()

    parser = argparse.ArgumentParser(
        description="Run the monthly NHL deep-dive analyst that audits the weekly agent."
    )
    parser.add_argument("--bets-csv", type=Path, default=default_data / "bets.csv")
    parser.add_argument("--betting-cache-dir", type=Path, default=default_data / "cache")
    parser.add_argument(
        "--analyst-cache-dir", type=Path, default=default_data / "analyst" / "cache"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_data / "analyst",
        help="Directory holding weekly reports; monthly reports/snapshots are written here too.",
    )
    parser.add_argument("--date", help="Report date in YYYY-MM-DD (defaults to today EST).")
    parser.add_argument("--max-scrape", type=int, default=50)
    parser.add_argument("--no-scrape", action="store_true")
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--send-email", action="store_true")
    args = parser.parse_args()

    result = run_monthly_analysis(
        bets_csv=args.bets_csv,
        output_dir=args.output_dir,
        analyst_cache_dir=args.analyst_cache_dir,
        betting_cache_dir=args.betting_cache_dir,
        date_iso=args.date,
        allow_scrape=not args.no_scrape,
        max_network_fetches=args.max_scrape,
        use_llm=not args.no_llm,
        send_email=args.send_email,
    )
    print(
        f"NHL Monthly Analyst complete for {result.date_iso}: analyzed {result.rows_analyzed} bet "
        f"rows, audited {result.weekly_reports_audited} weekly reports, wrote "
        f"{result.report_path} and {result.report_html_path} "
        f"(llm={result.used_llm}, email={result.email_sent})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
