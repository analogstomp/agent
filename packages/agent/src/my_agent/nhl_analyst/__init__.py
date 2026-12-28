"""Weekly & monthly NHL edge-tracking and refinement agent package.

Big-picture role:
    Sits downstream of `nhl_betting` (`packages/nhl-betting`) via file contracts under
    `packages/nhl-betting/data/` (`bets.csv`, `cache/`, `analyst/feedback.json`,
    `analyst/suggestions.json`). Audits realized performance, enriches games ethically
    from Covers.com, simulates Round-Robin tie parlays, and outputs reports for Wix CMS.
"""

from my_agent.nhl_analyst.analyst import NHLAnalystResult, build_analyst_agent, run_weekly_analysis

__all__ = ["NHLAnalystResult", "build_analyst_agent", "run_weekly_analysis"]
