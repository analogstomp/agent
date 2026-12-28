"""Ethical, cached Covers matchup context scraper (records, rosters, goalies, injuries, stats).

Big-picture role:
    Enriches `bets.csv` game URLs with deeper team/roster/goalie/injury/odds context for
    the weekly and monthly analyst agents. Runs read-only against Covers cache or HTTPS
    and caches parsed JSON under `data/analyst/cache/` so games are never re-fetched.

Dependencies:
    - Reuses (read-only) HTML snapshots saved by `nhl_betting` under `data/cache/YYYY-MM-DD/`
      without importing `nhl_betting`.
    - Consumed by `my_agent.nhl_analyst.analytics` (`MatchupContext`) and orchestrated by
      `my_agent.nhl_analyst.analyst` / `my_agent.nhl_analyst.monthly`.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

# REFACTOR(shared-http): Constants/headers and rate-limited `requests.Session` fetching mirror
# `nhl_betting.constants` / `nhl_betting.scraper`. Keep decoupled intentionally while the two
# packages stay separate, or extract a tiny shared HTTP/cache utility if merged later.
REQUEST_TIMEOUT_SECONDS = 20
REQUEST_DELAY_SECONDS = 2.0

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_WHITESPACE_RE = re.compile(r"\s+")
_HEADING_TEAMS_RE = re.compile(r"^\s*([A-Z]+)\s+vs\s+([A-Z]+)\b")


def _clean_text(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", value).strip()


@dataclass(slots=True)
class TeamRecordSummary:
    """Season record summary parsed from the matchup overview table."""

    team: str
    record: str
    ats: str
    ou: str
    away: str
    home: str


@dataclass(slots=True)
class InjuryEntry:
    """Single player injury entry parsed from Covers injury tables."""

    team_side: str  # "away" or "home"
    player: str
    position: str
    status: str
    date: str


@dataclass(slots=True)
class RosterStarter:
    """Starter / lineup entry parsed from Starters Last Game tables."""

    team_side: str  # "away" or "home"
    position: str
    number: str
    player: str


@dataclass(slots=True)
class GoalieStart:
    """Recent goaltender start parsed from Goaltenders Last 5 tables."""

    team_side: str  # "away" or "home"
    goalie: str
    date: str
    score: str
    result: str
    ga: str
    sa: str
    sv_pct: str
    ml: str = ""
    ou: str = ""


@dataclass(slots=True)
class MatchupContext:
    """Enriched matchup statistics, rosters, injuries, goaltenders, and odds/scores."""

    date: str
    game_url: str
    away_team: str = ""
    home_team: str = ""
    status: str = ""
    team_records: list[TeamRecordSummary] = field(default_factory=list)
    injuries: list[InjuryEntry] = field(default_factory=list)
    starters: list[RosterStarter] = field(default_factory=list)
    recent_goalies: list[GoalieStart] = field(default_factory=list)
    season_goalies: list[dict[str, str]] = field(default_factory=list)
    team_stats: dict[str, dict[str, tuple[str, str] | list[str]]] = field(default_factory=dict)
    odds_snapshot: dict[str, str] = field(default_factory=dict)
    final_scores: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize context to a JSON-friendly dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MatchupContext:
        """Deserialize a MatchupContext from cached JSON."""
        return cls(
            date=str(data.get("date", "")),
            game_url=str(data.get("game_url", "")),
            away_team=str(data.get("away_team", "")),
            home_team=str(data.get("home_team", "")),
            status=str(data.get("status", "")),
            team_records=[TeamRecordSummary(**r) for r in data.get("team_records", [])],
            injuries=[InjuryEntry(**i) for i in data.get("injuries", [])],
            starters=[RosterStarter(**s) for s in data.get("starters", [])],
            recent_goalies=[GoalieStart(**g) for g in data.get("recent_goalies", [])],
            season_goalies=list(data.get("season_goalies", [])),
            team_stats=dict(data.get("team_stats", {})),
            odds_snapshot=dict(data.get("odds_snapshot", {})),
            final_scores=dict(data.get("final_scores", {})),
        )


def _table_headers(table: BeautifulSoup) -> list[str]:
    return [_clean_text(th.get_text(" ", strip=True)) for th in table.find_all("th")]


def _table_rows(table: BeautifulSoup) -> list[list[str]]:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [_clean_text(td.get_text(" ", strip=True)) for td in tr.find_all("td")]
        if cells:
            rows.append(cells)
    return rows


def parse_matchup_context_html(html: str, game_url: str, date_iso: str) -> MatchupContext:
    """Parse team records, injuries, rosters, goaltenders, stats, and odds from Covers HTML."""
    soup = BeautifulSoup(html, "html.parser")
    context = MatchupContext(date=date_iso, game_url=game_url)

    h2 = soup.select_one("h2.founder-heading")
    if h2 is not None:
        heading = _clean_text(h2.get_text(" ", strip=True))
        match = _HEADING_TEAMS_RE.match(heading)
        if match:
            context.away_team, context.home_team = match.group(1), match.group(2)

    status_el = soup.select_one(".matchup-DateTime .matchup-time")
    if status_el is not None:
        context.status = _clean_text(status_el.get_text(" ", strip=True))

    injury_table_idx = 0
    starter_table_idx = 0
    goalie_last5_idx = 0

    for table in soup.find_all("table"):
        headers = _table_headers(table)
        upper_headers = [h.upper() for h in headers]
        rows = _table_rows(table)
        if not headers or not rows:
            continue

        # 1. Team season records overview
        if upper_headers[:6] == ["TEAM", "RECORD", "ATS", "O/U", "AWAY", "HOME"]:
            if not context.team_records:
                for cells in rows:
                    if len(cells) >= 6:
                        context.team_records.append(
                            TeamRecordSummary(
                                team=cells[0],
                                record=cells[1],
                                ats=cells[2],
                                ou=cells[3],
                                away=cells[4],
                                home=cells[5],
                            )
                        )
            continue

        # 2. Injuries
        if upper_headers[:4] == ["PLAYER", "POS", "STATUS", "DATE"]:
            side = "away" if injury_table_idx == 0 else "home"
            injury_table_idx += 1
            for cells in rows:
                if len(cells) >= 4:
                    status_clean = cells[2].split("(")[0].strip()
                    context.injuries.append(
                        InjuryEntry(
                            team_side=side,
                            player=cells[0],
                            position=cells[1],
                            status=status_clean,
                            date=cells[3],
                        )
                    )
            continue

        # 3. Starters / Lineups
        if upper_headers == ["POS", "#", "PLAYER"]:
            # Covers renders 2 starter tables (offense/defense + goalies) per team section.
            side = "away" if starter_table_idx < 2 else "home"
            starter_table_idx += 1
            for cells in rows:
                if len(cells) >= 3:
                    context.starters.append(
                        RosterStarter(
                            team_side=side,
                            position=cells[0],
                            number=cells[1],
                            player=cells[2],
                        )
                    )
            continue

        # 4. Goaltenders Last 5
        if len(upper_headers) >= 7 and upper_headers[1:7] == [
            "DATE",
            "SCORE",
            "W/L",
            "GA",
            "SA",
            "SV%",
        ]:
            side = "away" if goalie_last5_idx == 0 else "home"
            goalie_last5_idx += 1
            for cells in rows:
                if len(cells) >= 7:
                    context.recent_goalies.append(
                        GoalieStart(
                            team_side=side,
                            goalie=cells[0],
                            date=cells[1],
                            score=cells[2],
                            result=cells[3],
                            ga=cells[4],
                            sa=cells[5],
                            sv_pct=cells[6],
                            ml=cells[8] if len(cells) > 8 else "",
                            ou=cells[9] if len(cells) > 9 else "",
                        )
                    )
            continue

        # 5. Season goaltenders summary
        if len(upper_headers) >= 6 and upper_headers[1:6] == ["NAME", "S", "SV", "SV%", "WL"]:
            team_label = headers[0].replace("Goaltenders", "").strip()
            for cells in rows:
                if len(cells) >= 6:
                    context.season_goalies.append(
                        {
                            "team": team_label,
                            "name": cells[1],
                            "shots": cells[2],
                            "saves": cells[3],
                            "sv_pct": cells[4],
                            "record": cells[5],
                        }
                    )
            continue

        # 6. Team Stats comparison tables
        if upper_headers == ["OFFENSE", "STAT", "DEFENSE"]:
            bucket = context.team_stats.setdefault("goals_or_shots", {})
            for cells in rows:
                if len(cells) >= 3 and cells[1] not in bucket:
                    bucket[cells[1]] = [cells[0], cells[2]]
            continue

        if upper_headers == ["SHOOTING", "STAT", "SAVE PCT."]:
            bucket = context.team_stats.setdefault("shooting_vs_save", {})
            for cells in rows:
                if len(cells) >= 3:
                    bucket[cells[1]] = [cells[0], cells[2]]
            continue

        if upper_headers == ["POWERPLAY", "STAT", "PENALTY KILL"]:
            bucket = context.team_stats.setdefault("special_teams", {})
            for cells in rows:
                if len(cells) >= 3:
                    bucket[cells[1]] = [cells[0], cells[2]]
            continue

        # 7. Completed/live odds & linescore
        if "TEAM" in upper_headers and "ML" in upper_headers:
            ml_idx = upper_headers.index("ML")
            ou_idx = next(
                (i for i, h in enumerate(upper_headers) if "O/U" in h),
                None,
            )
            for cells in rows:
                if len(cells) > ml_idx:
                    team_code = cells[0]
                    context.odds_snapshot[f"{team_code}_ml"] = cells[ml_idx]
                    if ou_idx is not None and len(cells) > ou_idx:
                        context.odds_snapshot[f"{team_code}_ou"] = cells[ou_idx]
            continue

        if "TEAM" in upper_headers and "TOTAL" in upper_headers:
            tot_idx = upper_headers.index("TOTAL")
            for cells in rows:
                if len(cells) > tot_idx:
                    context.final_scores[cells[0]] = cells[tot_idx]

    return context


def _game_slug(game_url: str) -> str:
    return game_url.rstrip("/").split("/")[-1] or "game"


def _find_cached_html(betting_cache_dir: Path | None, date_iso: str, game_url: str) -> Path | None:
    if betting_cache_dir is None:
        return None
    slug = _game_slug(game_url)
    for suffix in ("_postgame.html", "_pregame.html"):
        candidate = betting_cache_dir / date_iso / f"{slug}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def _fetch_html(session: requests.Session, url: str) -> str:
    response = session.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.text


def enrich_matchup_contexts(
    game_entries: Sequence[tuple[str, str]],
    analyst_cache_dir: Path,
    *,
    betting_cache_dir: Path | None = None,
    allow_network: bool = True,
    max_network_fetches: int = 25,
    delay_seconds: float = REQUEST_DELAY_SECONDS,
    fetcher: Callable[[str], str] | None = None,
) -> dict[str, MatchupContext]:
    """Load cached matchup contexts or ethically scrape missing game pages once per URL."""
    analyst_cache_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, MatchupContext] = {}
    unique_entries: list[tuple[str, str]] = []
    seen_urls: set[str] = set()
    for date_iso, game_url in game_entries:
        if game_url and game_url not in seen_urls:
            seen_urls.add(game_url)
            unique_entries.append((date_iso, game_url))

    network_fetches = 0
    with requests.Session() as session:
        get_html = fetcher or (lambda url: _fetch_html(session, url))

        for date_iso, game_url in unique_entries:
            slug = _game_slug(game_url)
            json_cache = analyst_cache_dir / date_iso / f"{slug}_context.json"
            if json_cache.is_file():
                try:
                    results[game_url] = MatchupContext.from_dict(
                        json.loads(json_cache.read_text(encoding="utf-8"))
                    )
                    continue
                except (json.JSONDecodeError, TypeError, KeyError):
                    pass

            html_text: str | None = None
            cached_html_path = _find_cached_html(betting_cache_dir, date_iso, game_url)
            if cached_html_path is not None:
                html_text = cached_html_path.read_text(encoding="utf-8")
            elif allow_network and network_fetches < max_network_fetches:
                if network_fetches > 0 and delay_seconds > 0:
                    time.sleep(delay_seconds)
                try:
                    html_text = get_html(game_url)
                    network_fetches += 1
                except requests.RequestException:
                    continue

            if html_text is None:
                continue

            ctx = parse_matchup_context_html(html_text, game_url, date_iso)
            json_cache.parent.mkdir(parents=True, exist_ok=True)
            json_cache.write_text(json.dumps(ctx.to_dict(), indent=2) + "\n", encoding="utf-8")
            results[game_url] = ctx

    return results
