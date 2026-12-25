"""Render the daily NHL report into the branded static HTML template."""

from __future__ import annotations

import html
from pathlib import Path

from nhl_betting.scraper import MatchupAnalysis
from nhl_betting.storage import DataPaths, _atomic_write_text

TEMPLATE_PATH = Path(__file__).resolve().parents[2] / "templates" / "daily-report.html"


def _render_matchup(matchup: MatchupAnalysis) -> str:
    matchup_label = html.escape(matchup.matchup_label)
    division_note = (
        f'<span class="game-tag">{html.escape(matchup.division_note)}</span>'
        if matchup.division_note
        else ""
    )
    picks = [
        pick
        for enabled, pick in (
            (matchup.bet_combo, "Bet Combo Tie"),
            (matchup.bet_single, "Bet Single Tie"),
            (matchup.bet_over, "Bet Over"),
        )
        if enabled
    ]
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


def render_daily_report_html(date_iso: str, analyses: list[MatchupAnalysis]) -> str:
    """Render a date-specific ticket-style HTML report from parsed matchup data."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    combo_count = sum(matchup.bet_combo for matchup in analyses)
    single_count = sum(matchup.bet_single for matchup in analyses)
    over_count = sum(matchup.bet_over for matchup in analyses)
    matchup_html = (
        "".join(_render_matchup(matchup) for matchup in analyses)
        if analyses
        else '<div class="game-card">No NHL matchups scheduled today.</div>'
    )
    serial = f"{date_iso[8:10]}-{date_iso[5:7]}{date_iso[2:4]}-001100-NHL-00"
    replacements = {
        "{{SERIAL}}": html.escape(serial),
        "{{DATE}}": html.escape(date_iso),
        "{{MATCHUPS}}": matchup_html,
        "{{COMBO_COUNT}}": str(combo_count),
        "{{SINGLE_COUNT}}": str(single_count),
        "{{OVER_COUNT}}": str(over_count),
    }
    for token, value in replacements.items():
        template = template.replace(token, value)
    if "{{" in template:
        raise ValueError("Daily HTML template contains an unresolved placeholder.")
    return template


def write_daily_report_html(
    paths: DataPaths, date_iso: str, analyses: list[MatchupAnalysis]
) -> tuple[Path, Path]:
    """Write the stable hosted page and a date-stamped copy of the daily report."""
    html_content = render_daily_report_html(date_iso, analyses)
    site_dir = paths.root / "analyst" / "site"
    latest_path = site_dir / "index.html"
    dated_path = site_dir / "reports" / f"NHL_DAILY_REPORT_{date_iso.replace('-', '_')}.html"
    _atomic_write_text(latest_path, html_content)
    _atomic_write_text(dated_path, html_content)
    return latest_path, dated_path
