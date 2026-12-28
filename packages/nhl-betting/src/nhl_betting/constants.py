"""Constants, team metadata, thresholds, and Covers.com URLs.

Big-picture role:
    Single source of truth for `nhl_betting` scraping targets, polite request pacing,
    betting qualification thresholds (8/11 ties, 18 overs), and NHL team divisions.

Dependencies:
    - Imported by `daily`, `notes`, `review`, `reviewer`, `scraper`, `storage`, `wix_cms`.
    - Mirrored (without import coupling) by `packages/agent/src/my_agent/nhl_analyst/analytics.py`
      (`TEAM_META`) and `nhl_analyst/scraper.py` (request headers/timeouts).
"""

from __future__ import annotations

from pathlib import Path
from zoneinfo import ZoneInfo

WORKFLOW_TIMEZONE = ZoneInfo("America/New_York")

BASE_URL = "https://www.covers.com"
MATCHUPS_URL_TEMPLATE = f"{BASE_URL}/sports/nhl/matchups?selectedDate={{date_iso}}"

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

TEAM_HEADING_SELECTOR = "h2.founder-heading"
H2H_SECTION_CLASS = "Hockey-h2h-section"
HOME_SECTION_CLASS = "home-team-section"
AWAY_SECTION_CLASS = "away-team-section"

SECTION_LINK_CONTEXT = {
    H2H_SECTION_CLASS: "nhl-matchup-page-stats-tab-records-boxscores",
    HOME_SECTION_CLASS: "nhl-matchup-page-stats-tab-records-team-boxscores",
    AWAY_SECTION_CLASS: "nhl-matchup-page-stats-tab-records-team-boxscores",
}

TIE_COMBO_THRESHOLD = 8
TIE_SINGLE_THRESHOLD = 11
OVER_THRESHOLD = 18

APPLE_NOTE_TITLE = "*NHL DAILY REPORT*"

TEAMS: dict[str, dict[str, str]] = {
    # ===== ATLANTIC (EAST) =====
    "BOS": {"team": "boston-bruins", "div": "atlantic", "conf": "east"},
    "BUF": {"team": "buffalo-sabres", "div": "atlantic", "conf": "east"},
    "DET": {"team": "detroit-red-wings", "div": "atlantic", "conf": "east"},
    "FLA": {"team": "florida-panthers", "div": "atlantic", "conf": "east"},
    "MON": {"team": "montreal-canadiens", "div": "atlantic", "conf": "east"},
    "OTT": {"team": "ottawa-senators", "div": "atlantic", "conf": "east"},
    "TB": {"team": "tampa-bay-lightning", "div": "atlantic", "conf": "east"},
    "TOR": {"team": "toronto-maple-leafs", "div": "atlantic", "conf": "east"},
    # ===== METROPOLITAN (EAST) =====
    "CAR": {"team": "carolina-hurricanes", "div": "metropolitan", "conf": "east"},
    "CLB": {"team": "columbus-blue-jackets", "div": "metropolitan", "conf": "east"},
    "NJ": {"team": "new-jersey-devils", "div": "metropolitan", "conf": "east"},
    "NYI": {"team": "new-york-islanders", "div": "metropolitan", "conf": "east"},
    "NYR": {"team": "new-york-rangers", "div": "metropolitan", "conf": "east"},
    "PHI": {"team": "philadelphia-flyers", "div": "metropolitan", "conf": "east"},
    "PIT": {"team": "pittsburgh-penguins", "div": "metropolitan", "conf": "east"},
    "WAS": {"team": "washington-capitals", "div": "metropolitan", "conf": "east"},
    # ===== CENTRAL (WEST) =====
    "CHI": {"team": "chicago-blackhawks", "div": "central", "conf": "west"},
    "COL": {"team": "colorado-avalanche", "div": "central", "conf": "west"},
    "DAL": {"team": "dallas-stars", "div": "central", "conf": "west"},
    "MIN": {"team": "minnesota-wild", "div": "central", "conf": "west"},
    "NAS": {"team": "nashville-predators", "div": "central", "conf": "west"},
    "STL": {"team": "st-louis-blues", "div": "central", "conf": "west"},
    "WIN": {"team": "winnipeg-jets", "div": "central", "conf": "west"},
    "UTAH": {"team": "utah-hockey-club", "div": "central", "conf": "west"},
    # ===== PACIFIC (WEST) =====
    "ANA": {"team": "anaheim-ducks", "div": "pacific", "conf": "west"},
    "CAL": {"team": "calgary-flames", "div": "pacific", "conf": "west"},
    "EDM": {"team": "edmonton-oilers", "div": "pacific", "conf": "west"},
    "LA": {"team": "los-angeles-kings", "div": "pacific", "conf": "west"},
    "SJ": {"team": "san-jose-sharks", "div": "pacific", "conf": "west"},
    "SEA": {"team": "seattle-kraken", "div": "pacific", "conf": "west"},
    "VAN": {"team": "vancouver-canucks", "div": "pacific", "conf": "west"},
    "VEG": {"team": "vegas-golden-knights", "div": "pacific", "conf": "west"},
}

DEFAULT_DATA_DIR = Path("data")
