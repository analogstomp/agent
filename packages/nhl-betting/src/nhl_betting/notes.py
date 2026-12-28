"""Human-readable report formatting, Apple Notes, and email publishing.

Big-picture role:
    Formats the daily plain-text archive (`data/reports/NHL_REPORT_*.txt`), macOS Apple
    Notes HTML body (`osascript`), and multipart SMTP email (with `bets.csv` attached).
    Called by `nhl_betting.daily`.

Dependencies:
    - Internal: `nhl_betting.{constants,scraper,storage}`.
    - Callers: `nhl_betting.daily`.
    - Cross-package note: `packages/agent` (`nhl_analyst.analyst._send_analyst_email`)
      currently duplicates the SMTP connection/login boilerplate below.
"""

from __future__ import annotations

import html
import os
import smtplib
import ssl
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

from nhl_betting.constants import APPLE_NOTE_TITLE
from nhl_betting.scraper import MatchupAnalysis, summarize_matchup_counts
from nhl_betting.storage import BetRow, get_data_paths


def format_daily_report(
    date_iso: str,
    analyses: Sequence[MatchupAnalysis],
    reviewed_bets: Sequence[BetRow] = (),
) -> tuple[str, str]:
    """Build plain-text report and HTML body for Apple Notes."""
    text_lines: list[str] = [f"NHL DAILY REPORT - {date_iso}", ""]
    html_parts: list[str] = [
        f"<h1>{html.escape(APPLE_NOTE_TITLE)}</h1>",
        f"<p><strong>Date:</strong> {html.escape(date_iso)}</p>",
    ]

    if reviewed_bets:
        text_lines.append("PREVIOUS DAY REVIEW:")
        html_parts.append("<h2>Previous Day Results</h2><ul>")
        for bet in reviewed_bets:
            summary = (
                f"{bet.date} | {bet.away_team} @ {bet.home_team} "
                f"({bet.bet_type.upper()}): {bet.win_loss}"
            )
            if bet.result_detail:
                summary += f" [{bet.result_detail}]"
            text_lines.append(f"- {summary}")
            html_parts.append(f"<li>{html.escape(summary)}</li>")
        text_lines.append("")
        html_parts.append("</ul>")

    text_lines.append("TODAY'S MATCHUPS:")
    html_parts.append("<h2>Today's Matchups</h2>")

    if not analyses:
        text_lines.append("No NHL matchups scheduled today.")
        html_parts.append("<p>No NHL matchups scheduled today.</p>")

    for matchup in analyses:
        text_lines.append(matchup.matchup_label)
        card_lines = [f"<strong>{html.escape(matchup.matchup_label)}</strong>"]

        if matchup.division_note:
            text_lines.append(matchup.division_note)
            card_lines.append(html.escape(matchup.division_note))

        ties_line = (
            f"Ties: {matchup.tot_ties} "
            f"(H:{matchup.home_ties}, A:{matchup.away_ties}, H2H:{matchup.h2h_ties})"
        )
        overs_line = (
            f"Overs: {matchup.tot_overs} "
            f"(H:{matchup.home_overs}, A:{matchup.away_overs}, H2H:{matchup.h2h_overs})"
        )
        text_lines.extend([ties_line, overs_line])
        card_lines.extend([html.escape(ties_line), html.escape(overs_line)])

        for pick in matchup.qualifying_picks():
            text_lines.append(pick)
            card_lines.append(f"<strong>{html.escape(pick)}</strong>")

        text_lines.append("")
        html_parts.append("<p>" + "<br/>".join(card_lines) + "</p>")

    combo_count, single_count, over_count = summarize_matchup_counts(analyses)
    summary_lines = [
        f"Total Tie Combo Games: {combo_count}",
        f"Total Tie Single Games: {single_count}",
        f"Total Over Games: {over_count}",
        "",
    ]
    text_lines.extend(summary_lines)
    html_parts.append(
        "<h2>Ticket Summary</h2><p>" + "<br/>".join(html.escape(s) for s in summary_lines) + "</p>"
    )

    # RMRK : Added Usage Message
    html_parts.append(
        "<h3>How to Use</h3><p>"
        + "<br/>".join(
            html.escape(s)
            for s in [
                "# Games of last 10 (30 total) which went to overtime, or over, for:",
                "H:  Home team, A: Away team, H2H: Head to Head (which can be 4+ seasons)",
                "Single Ties (11/30) and Overs (18/30) to be bet as Straights or Combos",
                "Combo Ties (8/30) to be bet in Round Robin fashion, with or without the Straights",
                "  ex. 4 Tie Combos = bet 4 leg parlay, + 4x 3 leg parlay and/or 10x 2 leg parlay",
                "  More legs = less profit, albeit with higher hit rate.",
                "Divisional, and conference games are marked to help with close calls",
                "Bettor discretion is advised",
            ]
        )
        + "</p>"
    )

    return "\n".join(text_lines) + "\n", "".join(html_parts)


def _escape_applescript_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def update_apple_note(
    body_html: str,
    title: str = APPLE_NOTE_TITLE,
) -> None:
    """Create or update the named Apple Note in Notes.app."""
    safe_title = _escape_applescript_string(title)
    safe_body = _escape_applescript_string(body_html)
    applescript = f'''tell application "Notes"
    try
        set theNote to first note whose name is "{safe_title}"
        set body of theNote to "{safe_body}"
    on error
        make new note with properties {{body:"{safe_body}"}}
    end try
end tell
'''
    subprocess.run(["osascript", "-"], input=applescript, text=True, check=True)


def _parse_bool_env(value: str | None, *, default: bool = False) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


# REFACTOR(mailer-dedup): `EmailConfig` + `send_daily_email` duplicate SMTP transport setup
# with `packages/agent/src/my_agent/nhl_analyst/analyst.py:_send_analyst_email`.
@dataclass(frozen=True, slots=True)
class EmailConfig:
    """SMTP configuration for publishing the daily NHL report by email."""

    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    email_from: str
    email_to: tuple[str, ...]
    use_ssl: bool = False
    subject_prefix: str = "NHL Daily Report"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> EmailConfig:
        """Load and validate SMTP email configuration from environment variables."""
        source = os.environ if env is None else env
        smtp_host = source.get("SMTP_HOST", "").strip()
        raw_port = source.get("SMTP_PORT", "587").strip() or "587"
        try:
            smtp_port = int(raw_port)
        except ValueError as exc:
            raise ValueError(f"Invalid SMTP_PORT value: {raw_port!r}") from exc

        smtp_username = source.get("SMTP_USERNAME", "").strip()
        smtp_password = source.get("SMTP_PASSWORD", "").strip()
        email_from = source.get("EMAIL_FROM", "").strip() or smtp_username
        recipients = tuple(
            addr.strip() for addr in source.get("EMAIL_TO", "").split(",") if addr.strip()
        )
        use_ssl = _parse_bool_env(source.get("SMTP_USE_SSL"), default=(smtp_port == 465))
        subject_prefix = source.get("EMAIL_SUBJECT_PREFIX", "").strip() or "NHL Daily Report"

        missing: list[str] = []
        if not smtp_host:
            missing.append("SMTP_HOST")
        if not email_from:
            missing.append("EMAIL_FROM (or SMTP_USERNAME)")
        if not recipients:
            missing.append("EMAIL_TO")
        if missing:
            raise ValueError(f"Missing required email configuration: {', '.join(missing)}")

        return cls(
            smtp_host=smtp_host,
            smtp_port=smtp_port,
            smtp_username=smtp_username,
            smtp_password=smtp_password,
            email_from=email_from,
            email_to=recipients,
            use_ssl=use_ssl,
            subject_prefix=subject_prefix,
        )


def build_daily_email_message(
    date_iso: str,
    report_text: str,
    note_html: str,
    config: EmailConfig,
    csv_path: Path | str | None = None,
) -> EmailMessage:
    """Create a multipart plain-text + HTML EmailMessage for the daily report."""
    message = EmailMessage()
    message["Subject"] = f"{config.subject_prefix} - {date_iso}"
    message["From"] = config.email_from
    message["To"] = ", ".join(config.email_to)
    message.set_content(report_text)
    message.add_alternative(
        f"<!DOCTYPE html><html><body>{note_html}</body></html>",
        subtype="html",
    )

    if csv_path is not None:
        resolved_csv = Path(csv_path)
        if not resolved_csv.is_file():
            raise FileNotFoundError(f"CSV attachment not found: {resolved_csv}")
        message.add_attachment(
            resolved_csv.read_bytes(),
            maintype="text",
            subtype="csv",
            filename=resolved_csv.name,
        )
    return message


def send_smtp_message(
    message: EmailMessage,
    *,
    smtp_host: str,
    smtp_port: int,
    smtp_username: str = "",
    smtp_password: str = "",
    use_ssl: bool = False,
) -> None:
    """Send a prepared `EmailMessage` over SMTP using SSL or STARTTLS."""
    ssl_context = ssl.create_default_context()
    if use_ssl:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30, context=ssl_context) as server:
            if smtp_username and smtp_password:
                server.login(smtp_username, smtp_password)
            server.send_message(message)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.ehlo()
            server.starttls(context=ssl_context)
            server.ehlo()
            if smtp_username and smtp_password:
                server.login(smtp_username, smtp_password)
            server.send_message(message)


def send_daily_email(
    date_iso: str,
    report_text: str,
    note_html: str,
    config: EmailConfig | None = None,
    csv_path: Path | str | None = None,
) -> EmailMessage:
    """Publish the daily NHL report via SMTP."""
    resolved = config or EmailConfig.from_env()
    attachment_path = csv_path
    if attachment_path is None:
        default_csv = get_data_paths().bets_csv
        if default_csv.is_file():
            attachment_path = default_csv
    message = build_daily_email_message(date_iso, report_text, note_html, resolved, attachment_path)
    send_smtp_message(
        message,
        smtp_host=resolved.smtp_host,
        smtp_port=resolved.smtp_port,
        smtp_username=resolved.smtp_username,
        smtp_password=resolved.smtp_password,
        use_ssl=resolved.use_ssl,
    )
    return message
