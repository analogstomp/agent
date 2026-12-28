"""Standalone script wrapper for reviewing previous days' NHL bets (`nhl_betting.review:main`).

Big-picture role:
    Thin convenience entrypoint matching `nhl-review` in `pyproject.toml`. Run from
    `packages/nhl-betting/` so default `data/` paths resolve to `packages/nhl-betting/data/`.
"""

from nhl_betting.review import main

if __name__ == "__main__":
    raise SystemExit(main())
