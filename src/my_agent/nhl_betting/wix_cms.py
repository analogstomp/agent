"""Wix CMS provisioning: payload builder, REST client, and command hook."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from my_agent.nhl_betting.constants import REQUEST_TIMEOUT_SECONDS, WORKFLOW_TIMEZONE
from my_agent.nhl_betting.scraper import MatchupAnalysis
from my_agent.nhl_betting.storage import BetRow, _atomic_write_text, get_data_paths, load_bet_rows

DEFAULT_WIX_API_BASE_URL = "https://www.wixapis.com/wix-data/v2"
DEFAULT_WIX_REPORTS_COLLECTION = "NhlDailyReports"
DEFAULT_WIX_BETS_COLLECTION = "NhlBets"


@dataclass(frozen=True, slots=True)
class WixCMSConfig:
    """Configuration for syncing daily reports and bets to a future Wix CMS site."""

    api_key: str = ""
    site_id: str = ""
    reports_collection: str = DEFAULT_WIX_REPORTS_COLLECTION
    bets_collection: str = DEFAULT_WIX_BETS_COLLECTION
    command: str = ""
    api_base_url: str = DEFAULT_WIX_API_BASE_URL

    @property
    def is_api_configured(self) -> bool:
        """Return True when Wix Data REST API credentials are present."""
        return bool(self.api_key and self.site_id)

    @property
    def is_command_configured(self) -> bool:
        """Return True when an external Wix CMS CLI/script command is configured."""
        return bool(self.command)

    @property
    def is_configured(self) -> bool:
        """Return True when either the Wix REST API or command hook is configured."""
        return self.is_api_configured or self.is_command_configured

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> WixCMSConfig:
        """Load Wix CMS settings from environment variables."""
        source = os.environ if env is None else env
        return cls(
            api_key=source.get("WIX_API_KEY", "").strip(),
            site_id=source.get("WIX_SITE_ID", "").strip(),
            reports_collection=(
                source.get("WIX_REPORTS_COLLECTION", "").strip() or DEFAULT_WIX_REPORTS_COLLECTION
            ),
            bets_collection=(
                source.get("WIX_BETS_COLLECTION", "").strip() or DEFAULT_WIX_BETS_COLLECTION
            ),
            command=source.get("WIX_CMS_COMMAND", "").strip(),
            api_base_url=(
                source.get("WIX_API_BASE_URL", "").strip().rstrip("/") or DEFAULT_WIX_API_BASE_URL
            ),
        )


@dataclass(frozen=True, slots=True)
class WixSyncResult:
    """Outcome summary from staging or syncing a Wix CMS payload."""

    payload_path: Path
    synced: bool
    mode: str
    message: str


def _bet_row_to_wix_item(row: BetRow) -> dict[str, Any]:
    item_id = f"{row.date}_{row.away_team}_{row.home_team}_{row.bet_type}"
    return {
        "_id": item_id,
        "date": row.date,
        "homeTeam": row.home_team,
        "awayTeam": row.away_team,
        "homeLastTen": row.home_last_ten,
        "awayLastTen": row.away_last_ten,
        "h2hLastTen": row.h2h_last_ten,
        "betType": row.bet_type,
        "winLoss": row.win_loss,
        "betTier": row.bet_tier,
        "gameUrl": row.game_url,
        "resultDetail": row.result_detail,
    }


def _matchup_to_wix_dict(matchup: MatchupAnalysis) -> dict[str, Any]:
    return {
        "matchupLabel": matchup.matchup_label,
        "homeTeam": matchup.home_team,
        "awayTeam": matchup.away_team,
        "gameUrl": matchup.game_url,
        "divisionNote": matchup.division_note,
        "homeTies": matchup.home_ties,
        "awayTies": matchup.away_ties,
        "h2hTies": matchup.h2h_ties,
        "totTies": matchup.tot_ties,
        "homeOvers": matchup.home_overs,
        "awayOvers": matchup.away_overs,
        "h2hOvers": matchup.h2h_overs,
        "totOvers": matchup.tot_overs,
        "betCombo": matchup.bet_combo,
        "betSingle": matchup.bet_single,
        "betOver": matchup.bet_over,
    }


def build_wix_sync_payload(
    date_iso: str,
    analyses: Sequence[MatchupAnalysis],
    reviewed_bets: Sequence[BetRow],
    all_bets: Sequence[BetRow],
    report_text: str,
    note_html: str,
    config: WixCMSConfig | None = None,
) -> dict[str, Any]:
    """Build a structured JSON payload ready for Wix Data API or custom Wix CMS commands."""
    resolved = config or WixCMSConfig.from_env()
    matchups = [_matchup_to_wix_dict(matchup) for matchup in analyses]
    report_item = {
        "_id": f"report_{date_iso}",
        "date": date_iso,
        "title": f"NHL Daily Report - {date_iso}",
        "reportText": report_text,
        "reportHtml": note_html,
        "matchupCount": len(analyses),
        "tieComboCount": sum(1 for m in analyses if m.bet_combo),
        "tieSingleCount": sum(1 for m in analyses if m.bet_single),
        "overCount": sum(1 for m in analyses if m.bet_over),
        "matchups": matchups,
        "reviewedBets": [_bet_row_to_wix_item(bet) for bet in reviewed_bets],
    }
    return {
        "schemaVersion": 1,
        "date": date_iso,
        "collections": {
            "reports": resolved.reports_collection,
            "bets": resolved.bets_collection,
        },
        "reportItem": report_item,
        "betItems": [_bet_row_to_wix_item(row) for row in all_bets],
    }


def write_wix_payload(payload_path: Path, payload: Mapping[str, Any]) -> Path:
    """Atomically write the Wix CMS sync payload to JSON."""
    _atomic_write_text(payload_path, json.dumps(payload, indent=2) + "\n")
    return payload_path


class WixCMSClient:
    """Client for pushing daily reports and bet rows to Wix Data v2 collections."""

    def __init__(self, config: WixCMSConfig, session: requests.Session | None = None) -> None:
        if not config.is_api_configured:
            raise ValueError("WIX_API_KEY and WIX_SITE_ID are required for Wix Data API sync.")
        self.config = config
        self.session = session or requests.Session()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": self.config.api_key,
            "wix-site-id": self.config.site_id,
            "Content-Type": "application/json",
        }

    def save_daily_report(self, report_item: Mapping[str, Any]) -> dict[str, Any]:
        """Insert or update the daily report item in the configured Wix CMS collection."""
        url = f"{self.config.api_base_url}/items/save"
        body = {
            "dataCollectionId": self.config.reports_collection,
            "dataItem": {
                "id": report_item.get("_id"),
                "data": dict(report_item),
            },
        }
        response = self.session.post(
            url, headers=self._headers(), json=body, timeout=REQUEST_TIMEOUT_SECONDS
        )
        response.raise_for_status()
        return response.json() if response.content else {}

    def save_bets(self, bet_items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Bulk insert or update bet rows in the configured Wix CMS bets collection."""
        if not bet_items:
            return {"results": []}
        url = f"{self.config.api_base_url}/bulk/items/save"
        body = {
            "dataCollectionId": self.config.bets_collection,
            "dataItems": [{"id": item.get("_id"), "data": dict(item)} for item in bet_items],
        }
        response = self.session.post(
            url, headers=self._headers(), json=body, timeout=REQUEST_TIMEOUT_SECONDS
        )
        response.raise_for_status()
        return response.json() if response.content else {}


def run_wix_command(
    command: str,
    payload_path: Path,
    payload: Mapping[str, Any],
    config: WixCMSConfig,
) -> None:
    """Invoke a configured Wix CMS command/script with payload path, env, and JSON stdin."""
    argv = shlex.split(command)
    if not argv:
        raise ValueError("WIX_CMS_COMMAND cannot be empty when configured.")
    env = dict(os.environ)
    env["WIX_PAYLOAD_PATH"] = str(payload_path)
    env["WIX_REPORT_DATE"] = str(payload.get("date", ""))
    env["WIX_REPORTS_COLLECTION"] = config.reports_collection
    env["WIX_BETS_COLLECTION"] = config.bets_collection
    subprocess.run(
        [*argv, str(payload_path)],
        input=json.dumps(payload),
        text=True,
        env=env,
        check=True,
    )


def sync_wix_payload(
    payload: Mapping[str, Any],
    payload_path: Path,
    config: WixCMSConfig | None = None,
    *,
    session: requests.Session | None = None,
) -> WixSyncResult:
    """Write the Wix CMS payload and sync via command hook and/or Wix Data REST API."""
    resolved = config or WixCMSConfig.from_env()
    write_wix_payload(payload_path, payload)

    if not resolved.is_configured:
        return WixSyncResult(
            payload_path=payload_path,
            synced=False,
            mode="staged",
            message=(
                f"Staged Wix CMS payload at {payload_path}. "
                "Set WIX_CMS_COMMAND or WIX_API_KEY + WIX_SITE_ID to enable live sync."
            ),
        )

    modes: list[str] = []
    if resolved.is_command_configured:
        run_wix_command(resolved.command, payload_path, payload, resolved)
        modes.append("command")

    if resolved.is_api_configured:
        client = WixCMSClient(resolved, session=session)
        client.save_daily_report(payload["reportItem"])
        client.save_bets(payload["betItems"])
        modes.append("api")

    mode_label = "+".join(modes)
    return WixSyncResult(
        payload_path=payload_path,
        synced=True,
        mode=mode_label,
        message=f"Synced Wix CMS payload ({mode_label}) from {payload_path}.",
    )


def main() -> int:
    """CLI entry point for staging or syncing a Wix CMS payload."""
    load_dotenv()
    parser = argparse.ArgumentParser(description="Stage or sync NHL betting data to Wix CMS.")
    parser.add_argument(
        "--date",
        help="Target date in YYYY-MM-DD (defaults to today EST).",
    )
    parser.add_argument("--data-dir", type=Path, help="Override data directory path.")
    parser.add_argument(
        "--payload",
        type=Path,
        help="Explicit path to an existing Wix CMS JSON payload file.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if neither WIX_CMS_COMMAND nor WIX_API_KEY/WIX_SITE_ID is set.",
    )
    args = parser.parse_args()

    target_date = args.date or datetime.now(WORKFLOW_TIMEZONE).date().isoformat()
    paths = get_data_paths(args.data_dir)
    payload_path = args.payload or paths.wix_payload_file(target_date)
    config = WixCMSConfig.from_env()

    if payload_path.exists():
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
    else:
        report_path = paths.report_file(target_date)
        report_text = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
        all_bets = load_bet_rows(paths.bets_csv)
        payload = build_wix_sync_payload(
            target_date,
            analyses=[],
            reviewed_bets=[bet for bet in all_bets if bet.win_loss != "PENDING"],
            all_bets=all_bets,
            report_text=report_text,
            note_html="",
            config=config,
        )

    result = sync_wix_payload(payload, payload_path, config=config)
    print(result.message)
    if args.strict and not result.synced:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
