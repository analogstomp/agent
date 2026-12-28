"""CSV worksheet, HTML snapshot cache, and daily run-guard storage.

Big-picture role:
    Owns persistence for the `nhl-daily` / `nhl-review` pipeline:
    - `data/bets.csv` (shared ledger also read by `packages/agent/src/my_agent/nhl_analyst`)
    - `data/state/run_history.json` (single-run-per-day lock)
    - `data/cache/YYYY-MM-DD/` (HTML snapshots opportunistically reused by `nhl_analyst`)
    - `data/reports/` & `data/wix/`

Dependencies:
    - Internal: `nhl_betting.constants`.
    - Callers: `daily`, `html_report`, `notes`, `review`, `reviewer`, `scraper`, `wix_cms`.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from nhl_betting.constants import DEFAULT_DATA_DIR, WORKFLOW_TIMEZONE

CSV_FIELDNAMES = [
    "date",
    "home_team",
    "away_team",
    "home_last_ten",
    "away_last_ten",
    "h2h_last_ten",
    "bet_type",
    "line",
    "win_loss",
    "bet_tier",
    "game_url",
    "result_detail",
]


@dataclass(slots=True)
class BetRow:
    """Single bet record stored in the running CSV worksheet."""

    date: str
    home_team: str
    away_team: str
    home_last_ten: int
    away_last_ten: int
    h2h_last_ten: int
    bet_type: str
    line: str = ""
    win_loss: str = "PENDING"
    bet_tier: str = ""
    game_url: str = ""
    result_detail: str = ""

    def identity_key(self) -> tuple[str, str, str, str]:
        """Return the unique key preventing duplicate bets for the same game & type."""
        return (self.date, self.home_team, self.away_team, self.bet_type)


@dataclass(slots=True)
class DataPaths:
    """Resolved file-system paths under a base data directory."""

    root: Path

    @property
    def bets_csv(self) -> Path:
        return self.root / "bets.csv"

    @property
    def run_history_json(self) -> Path:
        return self.root / "state" / "run_history.json"

    @property
    def reports_dir(self) -> Path:
        return self.root / "reports"

    @property
    def cache_dir(self) -> Path:
        return self.root / "cache"

    @property
    def wix_dir(self) -> Path:
        return self.root / "wix"

    @property
    def site_dir(self) -> Path:
        return self.root / "site"

    def daily_cache_dir(self, date_iso: str) -> Path:
        return self.cache_dir / date_iso

    def report_file(self, date_iso: str) -> Path:
        return self.reports_dir / f"NHL_REPORT_{date_iso.replace('-', '_')}.txt"


def get_data_paths(data_dir: Path | None = None) -> DataPaths:
    """Build DataPaths and ensure base directories exist."""
    paths = DataPaths(root=data_dir or DEFAULT_DATA_DIR)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.run_history_json.parent.mkdir(parents=True, exist_ok=True)
    paths.reports_dir.mkdir(parents=True, exist_ok=True)
    paths.cache_dir.mkdir(parents=True, exist_ok=True)
    paths.wix_dir.mkdir(parents=True, exist_ok=True)
    return paths


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write text to `path` via a temporary file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


_atomic_write_text = atomic_write_text


def load_bet_rows(csv_path: Path) -> list[BetRow]:
    """Load all rows from the running CSV worksheet."""
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows: list[BetRow] = []
        for raw in reader:
            rows.append(
                BetRow(
                    date=raw["date"],
                    home_team=raw["home_team"],
                    away_team=raw["away_team"],
                    home_last_ten=int(raw["home_last_ten"]),
                    away_last_ten=int(raw["away_last_ten"]),
                    h2h_last_ten=int(raw["h2h_last_ten"]),
                    bet_type=raw["bet_type"],
                    line=raw.get("line") or "",
                    win_loss=raw.get("win_loss") or "PENDING",
                    bet_tier=raw.get("bet_tier") or "",
                    game_url=raw.get("game_url") or "",
                    result_detail=raw.get("result_detail") or "",
                )
            )
        return rows


def save_bet_rows(csv_path: Path, rows: list[BetRow]) -> None:
    """Atomically write all bet rows back to the running CSV worksheet."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{csv_path.name}.", dir=str(csv_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES)
            writer.writeheader()
            for row in rows:
                writer.writerow(asdict(row))
        os.replace(tmp_name, csv_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def append_unique_bets(csv_path: Path, new_rows: list[BetRow]) -> int:
    """Append bet rows that do not already exist in the worksheet; return added count."""
    existing = load_bet_rows(csv_path)
    seen = {row.identity_key() for row in existing}
    added = 0
    for row in new_rows:
        if row.identity_key() not in seen:
            existing.append(row)
            seen.add(row.identity_key())
            added += 1
    if added > 0 or not csv_path.exists():
        save_bet_rows(csv_path, existing)
    return added


def load_run_history(history_path: Path) -> dict[str, dict[str, object]]:
    """Read the daily execution manifest."""
    if not history_path.exists():
        return {}
    return json.loads(history_path.read_text(encoding="utf-8"))


def has_completed_daily_scrape(history_path: Path, date_iso: str) -> bool:
    """Return True if the daily scrape already ran successfully for date_iso."""
    history = load_run_history(history_path)
    entry = history.get(date_iso, {})
    return entry.get("daily_scrape_status") == "completed"


def record_daily_run(
    history_path: Path,
    date_iso: str,
    *,
    matchup_count: int,
    bets_added: int,
    note_updated: bool,
    email_sent: bool = False,
) -> None:
    """Persist completion metadata for date_iso so duplicate runs are blocked."""
    history = load_run_history(history_path)
    history[date_iso] = {
        "daily_scrape_status": "completed",
        "executed_at": datetime.now(WORKFLOW_TIMEZONE).isoformat(timespec="seconds"),
        "matchup_count": matchup_count,
        "bets_added": bets_added,
        "note_updated": note_updated,
        "email_sent": email_sent,
    }
    atomic_write_text(history_path, json.dumps(history, indent=2, sort_keys=True) + "\n")


def cleanup_previous_reports(reports_dir: Path, current_report: Path) -> list[Path]:
    """Delete prior NHL_REPORT_*.txt files in reports_dir after a new report is written."""
    if not reports_dir.exists():
        return []
    current_resolved = current_report.resolve()
    deleted: list[Path] = []
    for candidate in sorted(reports_dir.glob("NHL_REPORT_*.txt")):
        if candidate.is_file() and candidate.resolve() != current_resolved:
            candidate.unlink()
            deleted.append(candidate)
    return deleted
