"""NHL betting workflow package (`packages/nhl-betting`).

Big-picture role:
    Deterministic daily scraper (`nhl-daily`), prior-day bet grader (`nhl-review`),
    GitHub Pages HTML publisher, SMTP/Apple Notes publisher, and Wix Insights CMS
    sync (`nhl-wix-sync`). Maintains `data/bets.csv`, which is read downstream by
    `packages/agent` (`nhl_analyst`).
"""

from nhl_betting.daily import run_daily_workflow
from nhl_betting.review import run_review_workflow

__all__ = ["run_daily_workflow", "run_review_workflow"]
