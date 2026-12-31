"""Render the daily NHL report into the branded static HTML template.

Big-picture role:
    Produces the Kosty Covers ticket-style HTML published to GitHub Pages by
    `.github/workflows/daily-nhl-betting.yml` (and redeployed on demand by
    `publish-existing-weekly-report-to-wix.yml`).

Dependencies:
    - Internal: `nhl_betting.scraper` (`MatchupAnalysis`, `summarize_matchup_counts`),
      `nhl_betting.storage` (`DataPaths`, `atomic_write_text`).
    - Template: `src/nhl_betting/templates/daily-report.html`.
    - Callers: `nhl_betting.daily`.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from pathlib import Path

from nhl_betting.scraper import MatchupAnalysis, summarize_matchup_counts
from nhl_betting.storage import BetRow, DataPaths, atomic_write_text

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "daily-report.html"

_OUTCOME_CODES = {
    "WIN": "W",
    "LOSS": "L",
    "PUSH": "P",
}


def _render_matchup(matchup: MatchupAnalysis) -> str:
    matchup_label = html.escape(matchup.matchup_label)
    division_note = (
        f'<span class="game-tag">{html.escape(matchup.division_note)}</span>'
        if matchup.division_note
        else ""
    )
    picks = matchup.qualifying_picks()
    pick_html = (
        '<div class="game-picks">'
        + "".join(f'<div class="pick">{html.escape(pick)}</div>' for pick in picks)
        + "</div>"
        if picks
        else ""
    )
    return (
        '<div class="game-card">'
        '<div class="game-matchup">'
        f"<span>{matchup_label}</span>{division_note}"
        "</div>"
        '<div class="game-stats">'
        f"Ties: {matchup.tot_ties} (H:{matchup.home_ties}, A:{matchup.away_ties}, "
        f"H2H:{matchup.h2h_ties})<br />"
        f"Overs: {matchup.tot_overs} (H:{matchup.home_overs}, A:{matchup.away_overs}, "
        f"H2H:{matchup.h2h_overs})"
        f"</div>{pick_html}</div>"
    )


def _render_result(bet: BetRow) -> str:
    bet_type = bet.bet_type.strip().lower()
    if bet_type == "over":
        pick_label = bet.line.strip() or "OVER"
    elif bet_type == "tie":
        pick_label = "TIE"
    else:
        pick_label = bet.bet_type.strip().upper()

    outcome_raw = bet.win_loss.strip().upper()
    outcome = _OUTCOME_CODES.get(outcome_raw, outcome_raw)
    matchup = html.escape(f"{bet.away_team} @ {bet.home_team}")
    return (
        '<div class="result-row">'
        f'<span><span class="result-matchup">{matchup}</span> '
        f'<span class="result-pick">({html.escape(pick_label)})</span></span>'
        f'<span class="result-outcome">{html.escape(outcome)}</span>'
        "</div>"
    )


def render_daily_report_html(
    date_iso: str,
    analyses: list[MatchupAnalysis],
    reviewed_bets: Sequence[BetRow] = (),
) -> str:
    """Render a date-specific ticket-style HTML report from parsed matchup data."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    combo_count, single_count, over_count = summarize_matchup_counts(analyses)
    matchup_html = (
        "".join(_render_matchup(matchup) for matchup in analyses)
        if analyses
        else '<div class="game-card">No NHL matchups scheduled today.</div>'
    )
    results_html = (
        "".join(_render_result(bet) for bet in reviewed_bets)
        if reviewed_bets
        else '<div class="result-empty">No picks graded yesterday.</div>'
    )
    serial = f"{date_iso[8:10]}-{date_iso[5:7]}{date_iso[2:4]}-001100-NHL-00"
    replacements = {
        "{{SERIAL}}": html.escape(serial),
        "{{DATE}}": html.escape(date_iso),
        "{{MATCHUPS}}": matchup_html,
        "{{COMBO_COUNT}}": str(combo_count),
        "{{SINGLE_COUNT}}": str(single_count),
        "{{OVER_COUNT}}": str(over_count),
        "{{RESULTS}}": results_html,
    }
    for token, value in replacements.items():
        template = template.replace(token, value)
    if "{{" in template:
        raise ValueError("Daily HTML template contains an unresolved placeholder.")
    return template


def write_daily_report_html(
    paths: DataPaths,
    date_iso: str,
    analyses: list[MatchupAnalysis],
    reviewed_bets: Sequence[BetRow] = (),
) -> tuple[Path, Path]:
    """Write the stable hosted page and a date-stamped copy of the daily report."""
    html_content = render_daily_report_html(date_iso, analyses, reviewed_bets)
    latest_path = paths.site_dir / "index.html"
    dated_path = paths.site_dir / "reports" / f"NHL_DAILY_REPORT_{date_iso.replace('-', '_')}.html"
    atomic_write_text(latest_path, html_content)
    atomic_write_text(dated_path, html_content)
    return latest_path, dated_path
