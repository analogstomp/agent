"""Respectful Covers.com scraper and matchup parser.

Big-picture role:
    Stage 1 of the daily `nhl-daily` pipeline: fetches Covers scoreboard & matchup pages
    (respecting a 2s delay and `data/cache/YYYY-MM-DD/`), filters out future-dated games,
    counts 30-game ties/overs (`10` H2H + `10` Home + `10` Away), extracts pregame O/U line,
    and produces `MatchupAnalysis` objects converted into `BetRow` entries.

Dependencies:
    - Internal: `nhl_betting.{constants,storage,totals}`.
    - Callers: `nhl_betting.daily`, `nhl_betting.html_report`, `nhl_betting.notes`.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from nhl_betting.constants import (
    AWAY_SECTION_CLASS,
    BASE_URL,
    H2H_SECTION_CLASS,
    HOME_SECTION_CLASS,
    MATCHUPS_URL_TEMPLATE,
    OVER_THRESHOLD,
    REQUEST_DELAY_SECONDS,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT_SECONDS,
    SECTION_LINK_CONTEXT,
    TEAM_HEADING_SELECTOR,
    TEAMS,
    TIE_COMBO_THRESHOLD,
    TIE_SINGLE_THRESHOLD,
)
from nhl_betting.storage import BetRow
from nhl_betting.totals import extract_total_line, format_over_line

_HEADING_TEAMS_RE = re.compile(r"^\s*([A-Z]+)\s+vs\s+([A-Z]+)\b")
logger = logging.getLogger(__name__)
_SCHEDULE_DATE_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+\d{1,2}(?:,?\s+\d{4})?\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class MatchupAnalysis:
    """Parsed tie and over statistics for one NHL matchup."""

    date: str
    matchup_label: str
    home_team: str
    away_team: str
    game_url: str
    home_div: str
    home_conf: str
    away_div: str
    away_conf: str
    home_ties: int
    away_ties: int
    h2h_ties: int
    home_overs: int
    away_overs: int
    h2h_overs: int
    over_line: str = ""

    @property
    def tot_ties(self) -> int:
        return self.home_ties + self.away_ties + self.h2h_ties

    @property
    def tot_overs(self) -> int:
        return self.home_overs + self.away_overs + self.h2h_overs

    @property
    def bet_combo(self) -> bool:
        return self.tot_ties >= TIE_COMBO_THRESHOLD

    @property
    def bet_single(self) -> bool:
        return self.tot_ties >= TIE_SINGLE_THRESHOLD

    @property
    def bet_over(self) -> bool:
        return self.tot_overs >= OVER_THRESHOLD

    @property
    def division_note(self) -> str | None:
        if self.home_div and self.home_div == self.away_div:
            return "Division game"
        if self.home_conf and self.home_conf == self.away_conf:
            return "Conference game"
        return None

    def qualifying_picks(self) -> list[str]:
        """Return ordered human-readable pick labels for qualifying bets."""
        return [
            label
            for enabled, label in (
                (self.bet_combo, "Bet Combo Tie"),
                (self.bet_single, "Bet Single Tie"),
                (self.bet_over, "Bet Over"),
            )
            if enabled
        ]

    def to_bet_rows(self) -> list[BetRow]:
        """Create worksheet BetRow entries determined by qualifying bet types."""
        rows: list[BetRow] = []
        if self.bet_combo or self.bet_single:
            tier = "combo+single" if self.bet_single else "combo"
            rows.append(
                BetRow(
                    date=self.date,
                    home_team=self.home_team,
                    away_team=self.away_team,
                    home_last_ten=self.home_ties,
                    away_last_ten=self.away_ties,
                    h2h_last_ten=self.h2h_ties,
                    bet_type="tie",
                    win_loss="PENDING",
                    bet_tier=tier,
                    game_url=self.game_url,
                )
            )
        if self.bet_over:
            rows.append(
                BetRow(
                    date=self.date,
                    home_team=self.home_team,
                    away_team=self.away_team,
                    home_last_ten=self.home_overs,
                    away_last_ten=self.away_overs,
                    h2h_last_ten=self.h2h_overs,
                    bet_type="over",
                    line=self.over_line,
                    win_loss="PENDING",
                    bet_tier="over",
                    game_url=self.game_url,
                )
            )
        return rows


def summarize_matchup_counts(analyses: Sequence[MatchupAnalysis]) -> tuple[int, int, int]:
    """Return (combo_count, single_count, over_count) across a daily slate."""
    return (
        sum(matchup.bet_combo for matchup in analyses),
        sum(matchup.bet_single for matchup in analyses),
        sum(matchup.bet_over for matchup in analyses),
    )


def extract_matchup_urls(scoreboard_html: str) -> list[str]:
    """Extract pregame NHL matchup URLs from the Covers scoreboard HTML."""
    soup = BeautifulSoup(scoreboard_html, "html.parser")
    matchup_links = soup.find_all(
        "a",
        class_="matchup-btn-link",
        attrs={"data-linkcont": "nhl-scoreboard-page-pregame-matchup-click"},
    )
    urls: list[str] = []
    seen: set[str] = set()
    for link in matchup_links:
        href = link.get("href")
        if not href:
            continue
        full_url = href if href.startswith("http") else f"{BASE_URL}{href}"
        if full_url not in seen:
            seen.add(full_url)
            urls.append(full_url)
    return urls


def _resolve_ou_column_index(section: BeautifulSoup, default_idx: int = 4) -> int:
    table = section.find("table")
    if table is None:
        return default_idx
    headers = [th.get_text(" ", strip=True).upper() for th in table.find_all("th")]
    for idx, header in enumerate(headers):
        if header == "O/U":
            return idx
    return default_idx


def _parse_section_counts(soup: BeautifulSoup, section_class: str) -> tuple[int, int]:
    """Count ties (OT/SO) and overs in one 10-game section."""
    section = soup.find("section", class_=section_class)
    if section is None:
        return 0, 0

    ind_ou = _resolve_ou_column_index(section, default_idx=4)
    link_cont = SECTION_LINK_CONTEXT[section_class]
    score_links = section.find_all("a", attrs={"data-linkcont": link_cont})

    ties = 0
    overs = 0
    for score_link in score_links:
        str_score = score_link.get_text(strip=True).upper()
        if "OT" in str_score or "SO" in str_score:
            ties += 1
        row = score_link.find_parent("tr")
        if row is None:
            continue
        cells = row.find_all("td")
        if len(cells) <= ind_ou:
            continue
        str_ou = cells[ind_ou].get_text(strip=True).lower()
        if str_ou.startswith("o"):
            overs += 1
    return ties, overs


def parse_matchup_html(matchup_html: str, game_url: str, date_iso: str) -> MatchupAnalysis | None:
    """Parse one Covers NHL matchup page into a MatchupAnalysis."""
    soup = BeautifulSoup(matchup_html, "html.parser")
    h2 = soup.select_one(TEAM_HEADING_SELECTOR)
    if h2 is None:
        return None

    heading_text = h2.get_text(" ", strip=True)
    match = _HEADING_TEAMS_RE.match(heading_text)
    if match:
        away_team, home_team = match.group(1), match.group(2)
        matchup_label = f"{away_team} vs {home_team}"
    else:
        snippet = heading_text[:10]
        away_team = snippet[:3].strip()
        home_team = snippet[-4:].strip()
        matchup_label = snippet

    home_meta = TEAMS.get(home_team, {"div": "", "conf": ""})
    away_meta = TEAMS.get(away_team, {"div": "", "conf": ""})

    h2h_ties, h2h_overs = _parse_section_counts(soup, H2H_SECTION_CLASS)
    home_ties, home_overs = _parse_section_counts(soup, HOME_SECTION_CLASS)
    away_ties, away_overs = _parse_section_counts(soup, AWAY_SECTION_CLASS)

    return MatchupAnalysis(
        date=date_iso,
        matchup_label=matchup_label,
        home_team=home_team,
        away_team=away_team,
        game_url=game_url,
        home_div=home_meta["div"],
        home_conf=home_meta["conf"],
        away_div=away_meta["div"],
        away_conf=away_meta["conf"],
        home_ties=home_ties,
        away_ties=away_ties,
        h2h_ties=h2h_ties,
        home_overs=home_overs,
        away_overs=away_overs,
        h2h_overs=h2h_overs,
        over_line=format_over_line(
            extract_total_line(
                soup,
                skip_classes=(H2H_SECTION_CLASS, HOME_SECTION_CLASS, AWAY_SECTION_CLASS),
            )
        ),
    )


def _fetch_html(session: requests.Session, url: str) -> str:
    response = session.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.text


def _game_cache_filename(game_url: str) -> str:
    slug = game_url.rstrip("/").split("/")[-1]
    return f"{slug}_pregame.html"


def _parse_schedule_date(value: str, reference_date: date) -> date | None:
    value = value.strip()
    if not value:
        return None

    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        pass

    weekday_stripped = re.sub(
        r"^(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s*,?\s*",
        "",
        value,
        flags=re.IGNORECASE,
    )
    for candidate in _SCHEDULE_DATE_RE.findall(weekday_stripped):
        for date_format in ("%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y"):
            try:
                return datetime.strptime(candidate, date_format).date()
            except ValueError:
                continue
        for date_format in ("%B %d", "%b %d"):
            try:
                parsed = datetime.strptime(candidate, date_format).date()
            except ValueError:
                continue
            year = reference_date.year
            if parsed.month - reference_date.month > 6:
                year -= 1
            elif reference_date.month - parsed.month > 6:
                year += 1
            return parsed.replace(year=year)
    return None


def _scheduled_game_date(matchup_html: str, reference_date: date) -> date | None:
    """Find a matchup's scheduled date from page metadata or its displayed date."""
    soup = BeautifulSoup(matchup_html, "html.parser")
    date_values: list[str] = []
    for element in soup.select(
        ".matchup-DateTime [datetime], .matchup-DateTime [data-date], "
        ".matchup-DateTime [data-game-date], [data-game-date]"
    ):
        for attribute in ("datetime", "data-date", "data-game-date"):
            value = element.get(attribute)
            if value:
                date_values.append(str(value))

    for script in soup.select('script[type="application/ld+json"]'):
        try:
            structured_data = json.loads(script.string or script.get_text())
        except json.JSONDecodeError:
            continue

        pending = [structured_data]
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                for key, value in item.items():
                    if key in {"startDate", "start_date", "gameDate", "game_date"}:
                        if isinstance(value, str):
                            date_values.append(value)
                    elif isinstance(value, (dict, list)):
                        pending.append(value)
            elif isinstance(item, list):
                pending.extend(item)

    for element in soup.select(".matchup-DateTime, .matchup-date, .game-date"):
        date_values.append(element.get_text(" ", strip=True))

    for value in date_values:
        parsed = _parse_schedule_date(value, reference_date)
        if parsed is not None:
            return parsed
    return None


def scrape_daily_matchups(
    date_iso: str,
    cache_dir: Path,
    *,
    use_cache: bool = True,
    delay_seconds: float = REQUEST_DELAY_SECONDS,
    fetcher: Callable[[str], str] | None = None,
) -> list[MatchupAnalysis]:
    """Fetch today's scoreboard and individual matchup pages once, caching HTML to disk."""
    target_date = date.fromisoformat(date_iso)
    cache_dir.mkdir(parents=True, exist_ok=True)
    scoreboard_cache = cache_dir / "scoreboard.html"

    with requests.Session() as session:
        get_html = fetcher or (lambda url: _fetch_html(session, url))

        if use_cache and scoreboard_cache.exists():
            scoreboard_html = scoreboard_cache.read_text(encoding="utf-8")
        else:
            scoreboard_url = MATCHUPS_URL_TEMPLATE.format(date_iso=date_iso)
            scoreboard_html = get_html(scoreboard_url)
            scoreboard_cache.write_text(scoreboard_html, encoding="utf-8")

        matchup_urls = extract_matchup_urls(scoreboard_html)
        analyses: list[MatchupAnalysis] = []

        for idx, game_url in enumerate(matchup_urls):
            page_cache = cache_dir / _game_cache_filename(game_url)
            if use_cache and page_cache.exists():
                page_html = page_cache.read_text(encoding="utf-8")
            else:
                if idx > 0 and delay_seconds > 0:
                    time.sleep(delay_seconds)
                page_html = get_html(game_url)
                page_cache.write_text(page_html, encoding="utf-8")

            scheduled_date = _scheduled_game_date(page_html, target_date)
            if scheduled_date is None:
                logger.info("Skipping matchup with unknown scheduled date: %s", game_url)
                continue
            if scheduled_date > target_date:
                continue

            analysis = parse_matchup_html(page_html, game_url, date_iso)
            if analysis is not None:
                analyses.append(analysis)

    return analyses
