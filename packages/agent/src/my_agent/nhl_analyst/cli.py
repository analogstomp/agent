"""CLI entry point (`nhl-analyst`) and shared CLI helpers for NHL Analyst runs.

Big-picture role:
    Resolves default `packages/nhl-betting/data/` paths when run from the repo root (or
    `data/` when run standalone) and delegates to `nhl_analyst.analyst.run_weekly_analysis`.

Dependencies:
    - Internal: `my_agent.nhl_analyst.analyst.run_weekly_analysis`.
    - Also imported by: `my_agent.nhl_analyst.monthly_cli`.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from dotenv import load_dotenv

from my_agent.nhl_analyst.analyst import run_weekly_analysis


def resolve_default_data_root() -> Path:
    """Resolve `packages/nhl-betting/data` in the monorepo or `data` standalone."""
    monorepo_data = Path("packages/nhl-betting/data")
    if (monorepo_data / "bets.csv").is_file() or monorepo_data.is_dir():
        return monorepo_data
    return Path("data")


def add_common_analyst_args(
    parser: argparse.ArgumentParser,
    default_data: Path,
    *,
    default_max_scrape: int,
) -> None:
    """Register CLI arguments shared by weekly and monthly NHL analyst entrypoints."""
    parser.add_argument(
        "--bets-csv",
        type=Path,
        default=default_data / "bets.csv",
        help="Path to bets.csv (defaults to packages/nhl-betting/data/bets.csv).",
    )
    parser.add_argument(
        "--betting-cache-dir",
        type=Path,
        default=default_data / "cache",
        help="Optional path to nhl-betting's HTML cache directory.",
    )
    parser.add_argument(
        "--analyst-cache-dir",
        type=Path,
        default=default_data / "analyst" / "cache",
        help="Directory to store parsed matchup context JSON cache.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_data / "analyst",
        help="Directory to write Markdown/HTML reports and JSON snapshots.",
    )
    parser.add_argument("--date", help="Report date in YYYY-MM-DD (defaults to today EST).")
    parser.add_argument(
        "--max-scrape",
        type=int,
        default=default_max_scrape,
        help=(f"Maximum uncached Covers pages to fetch ethically (default {default_max_scrape})."),
    )
    parser.add_argument(
        "--no-scrape",
        action="store_true",
        help="Disable network scraping and rely solely on cached HTML/JSON.",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Compute deterministic telemetry & tables without calling Gemini.",
    )
    parser.add_argument(
        "--send-email",
        action="store_true",
        help="Email the analyst report using SMTP_* / EMAIL_* environment variables.",
    )


def main() -> int:
    """Run the weekly NHL Analyst agent from the command line."""
    load_dotenv()
    default_data = resolve_default_data_root()

    parser = argparse.ArgumentParser(
        description="Run the weekly NHL betting edge-tracking & refinement analyst agent."
    )
    add_common_analyst_args(parser, default_data, default_max_scrape=25)
    args = parser.parse_args()

    result = run_weekly_analysis(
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
        f"NHL Analyst complete for {result.date_iso}: analyzed {result.rows_analyzed} bet rows, "
        f"enriched {result.contexts_enriched} matchup contexts, wrote {result.report_path} "
        f"and {result.report_html_path} "
        f"(llm={result.used_llm}, email={result.email_sent})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
