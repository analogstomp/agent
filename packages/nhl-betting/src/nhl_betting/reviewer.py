"""Completed-game result scraper for reviewing previous days' NHL bets.

Big-picture role:
    Grades `PENDING` rows in `data/bets.csv` dated strictly before today (`nhl-review`).
    Deduplicates game URLs, caches final postgame HTML under `data/cache/YYYY-MM-DD/`,
    evaluates `tie` via OT/SO status/linescore, and evaluates `over` via stored/page line
    + regulation/OT goal total (falling back to Covers' `O/U (Margin)` cell).

Dependencies:
    - Internal: `nhl_betting.{constants,storage,totals}`.
    - Callers: `nhl_betting.review`.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from nhl_betting.constants import (
    REQUEST_DELAY_SECONDS,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT_SECONDS,
)
from nhl_betting.storage import BetRow
from nhl_betting.totals import (
    extract_total_goals,
    extract_total_line,
    format_over_line,
    line_value,
    parse_ou_cell,
)

_STATUS_OT_SO_TOKEN_RE = re.compile(r"\b(?:OT|SO)\b", re.IGNORECASE)
_PERIOD_MARKERS = {"1", "2", "3", "1ST", "2ND", "3RD"}
_OT_SO_MARKERS = {"OT", "SO"}


@dataclass(slots=True)
class GameOutcome:
    """Parsed final outcome of a completed NHL game."""

    is_final: bool
    went_to_ot_or_so: bool
    ou_outcome: str | None  # "OVER", "UNDER", "PUSH", or None
    detail: str
    total_goals: int | None = None
    line: str | None = None


def _is_game_final(soup: BeautifulSoup) -> tuple[bool, str]:
    status_el = soup.select_one(".matchup-DateTime .matchup-time")
    if status_el is None:
        return False, ""
    status_text = status_el.get_text(" ", strip=True)
    return ("final" in status_text.lower()), status_text


def _is_scoring_or_linescore_table(headers: list[str], text: str) -> bool:
    """Return True if a table resembles an NHL linescore or scoring breakdown."""
    header_set = set(headers)
    has_period_cols = len(_PERIOD_MARKERS & header_set) >= 2
    has_ot_so_col = bool(_OT_SO_MARKERS & header_set)
    has_scoring_label = "Scoring - Period OT" in text or "Scoring - Shootout" in text

    return (has_period_cols and has_ot_so_col) or has_scoring_label


def _detect_ot_or_so(soup: BeautifulSoup, status_text: str) -> bool:
    if _STATUS_OT_SO_TOKEN_RE.search(status_text):
        return True

    for table in soup.find_all("table"):
        headers = [
            token.upper()
            for th in table.find_all("th")
            for token in re.findall(r"[A-Z0-9]+", th.get_text(" ", strip=True).upper())
        ]
        text = table.get_text(" ", strip=True)

        if not _is_scoring_or_linescore_table(headers, text):
            continue

        header_set = set(headers)
        if _OT_SO_MARKERS & header_set:
            return True
        if "Scoring - Period OT" in text or "Scoring - Shootout" in text:
            return True

    return False


def _extract_ou_outcome(soup: BeautifulSoup) -> tuple[str | None, str]:
    """Read the O/U (Margin) table directly from the completed game page."""
    for table in soup.find_all("table"):
        headers = [th.get_text(" ", strip=True) for th in table.find_all("th")]
        ou_col_idx = next(
            (idx for idx, header in enumerate(headers) if "O/U" in header and "Margin" in header),
            None,
        )
        if ou_col_idx is None:
            continue

        ou_cells: list[str] = []
        for row in table.find_all("tr"):
            cells = [td.get_text(" ", strip=True) for td in row.find_all("td")]
            if len(cells) > ou_col_idx:
                ou_cells.append(cells[ou_col_idx])

        for cell_text in ou_cells:
            if "push" in cell_text.lower():
                return "PUSH", cell_text
            side, _, margin = parse_ou_cell(cell_text)
            if side and margin:
                return ("OVER" if side == "o" else "UNDER"), cell_text

        if ou_cells and all(re.match(r"^\d+(?:\.\d+)?[ou]$", c, re.I) for c in ou_cells):
            return "PUSH", f"Push ({ou_cells[0]})"

    return None, ""


def parse_completed_game_html(html: str) -> GameOutcome:
    """Parse a completed Covers NHL game page for OT/SO and Over/Under outcomes."""
    soup = BeautifulSoup(html, "html.parser")
    is_final, status_text = _is_game_final(soup)
    if not is_final:
        return GameOutcome(
            is_final=False,
            went_to_ot_or_so=False,
            ou_outcome=None,
            detail=status_text or "Not Final",
        )

    went_to_ot_or_so = _detect_ot_or_so(soup, status_text)
    ou_outcome, ou_detail = _extract_ou_outcome(soup)
    total_goals = extract_total_goals(soup)
    page_line = extract_total_line(soup)

    parts = [status_text]
    if went_to_ot_or_so and "OT" not in status_text.upper() and "SO" not in status_text.upper():
        parts.append("OT/SO")
    if ou_detail:
        parts.append(ou_detail)

    return GameOutcome(
        is_final=True,
        went_to_ot_or_so=went_to_ot_or_so,
        ou_outcome=ou_outcome,
        detail=" | ".join(parts),
        total_goals=total_goals,
        line=page_line,
    )


def evaluate_bet_outcome(bet_type: str, outcome: GameOutcome, line: str = "") -> tuple[str, str]:
    """Return (win_loss, result_detail) for a bet row given a parsed GameOutcome."""
    if not outcome.is_final:
        return "PENDING", outcome.detail

    normalized = bet_type.strip().lower()
    if normalized == "tie":
        return ("WIN" if outcome.went_to_ot_or_so else "LOSS"), outcome.detail

    if normalized == "over":
        effective_line = line or format_over_line(outcome.line)
        graded = _grade_over_from_total(effective_line, outcome)
        if graded is not None:
            return graded, f"{outcome.detail} | {outcome.total_goals}g vs {effective_line}"
        if outcome.ou_outcome == "OVER":
            return "WIN", outcome.detail
        if outcome.ou_outcome == "PUSH":
            return "PUSH", outcome.detail
        if outcome.ou_outcome == "UNDER":
            return "LOSS", outcome.detail
        return "PENDING", outcome.detail

    raise ValueError(f"Unsupported bet_type: {bet_type}")


def _grade_over_from_total(line: str, outcome: GameOutcome) -> str | None:
    """Grade an over from the goal total and line when the page O/U cell is unavailable."""
    threshold = line_value(line)
    if threshold is None or outcome.total_goals is None:
        return None
    if outcome.total_goals > threshold:
        return "WIN"
    return "PUSH" if outcome.total_goals == threshold else "LOSS"


def _postgame_cache_file(cache_root: Path, bet: BetRow) -> Path:
    slug = bet.game_url.rstrip("/").split("/")[-1]
    return cache_root / bet.date / f"{slug}_postgame.html"


def review_pending_bets(
    rows: list[BetRow],
    before_date_iso: str,
    cache_root: Path,
    *,
    delay_seconds: float = REQUEST_DELAY_SECONDS,
    fetcher: Callable[[str], str] | None = None,
) -> tuple[list[BetRow], list[BetRow]]:
    """Fetch completed game pages once per URL and populate win_loss on pending prior-day bets."""
    pending_indices = [
        idx
        for idx, row in enumerate(rows)
        if row.win_loss == "PENDING" and row.date < before_date_iso and row.game_url
    ]
    if not pending_indices:
        return rows, []

    outcomes_by_url: dict[str, GameOutcome] = {}
    updated_rows: list[BetRow] = []

    with requests.Session() as session:

        def _get_html(url: str) -> str:
            if fetcher is not None:
                return fetcher(url)
            resp = session.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
            resp.raise_for_status()
            return resp.text

        fetched_from_network = 0
        for idx in pending_indices:
            bet = rows[idx]
            if bet.game_url not in outcomes_by_url:
                cache_file = _postgame_cache_file(cache_root, bet)
                outcome: GameOutcome | None = None
                if cache_file.exists():
                    cached_outcome = parse_completed_game_html(
                        cache_file.read_text(encoding="utf-8")
                    )
                    if cached_outcome.is_final:
                        outcome = cached_outcome

                if outcome is None:
                    if fetched_from_network > 0 and delay_seconds > 0:
                        time.sleep(delay_seconds)
                    html = _get_html(bet.game_url)
                    fetched_from_network += 1
                    outcome = parse_completed_game_html(html)
                    if outcome.is_final:
                        cache_file.parent.mkdir(parents=True, exist_ok=True)
                        cache_file.write_text(html, encoding="utf-8")

                outcomes_by_url[bet.game_url] = outcome

            outcome = outcomes_by_url[bet.game_url]
            win_loss, detail = evaluate_bet_outcome(bet.bet_type, outcome, bet.line)
            if bet.bet_type.strip().lower() == "over" and not bet.line:
                bet.line = format_over_line(outcome.line)
            bet.win_loss = win_loss
            bet.result_detail = detail
            if win_loss != "PENDING":
                updated_rows.append(bet)

    return rows, updated_rows
