"""Standalone script wrapper for the daily NHL matchup scrape (`nhl_betting.daily:main`).

Big-picture role:
    Thin convenience entrypoint matching `nhl-daily` in `pyproject.toml`. Run from
    `packages/nhl-betting/` so default `data/` paths resolve to `packages/nhl-betting/data/`.
"""

from nhl_betting.daily import main

if __name__ == "__main__":
    raise SystemExit(main())
