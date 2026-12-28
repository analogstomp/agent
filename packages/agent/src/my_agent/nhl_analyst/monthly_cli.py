"""CLI entry point (`nhl-monthly-analyst`) for the monthly NHL Analyst agent.

Big-picture role:
    Reuses shared CLI argument parsing from `nhl_analyst.cli` and invokes
    `my_agent.nhl_analyst.monthly.run_monthly_analysis`.

Dependencies:
    - Internal: `my_agent.nhl_analyst.cli`, `my_agent.nhl_analyst.monthly.run_monthly_analysis`.
"""

from __future__ import annotations

import argparse

from dotenv import load_dotenv

from my_agent.nhl_analyst.cli import add_common_analyst_args, resolve_default_data_root
from my_agent.nhl_analyst.monthly import run_monthly_analysis


def main() -> int:
    """Run the monthly NHL Analyst agent from the command line."""
    load_dotenv()
    default_data = resolve_default_data_root()

    parser = argparse.ArgumentParser(
        description="Run the monthly NHL deep-dive analyst that audits the weekly agent."
    )
    add_common_analyst_args(parser, default_data, default_max_scrape=50)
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
