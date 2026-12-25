"""Wix CMS provisioning: payload builder, REST client, and command hook."""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from mimetypes import guess_type
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import requests
from bs4 import BeautifulSoup, NavigableString, Tag
from dotenv import load_dotenv

from nhl_betting.constants import REQUEST_TIMEOUT_SECONDS, WORKFLOW_TIMEZONE
from nhl_betting.scraper import MatchupAnalysis
from nhl_betting.storage import BetRow, _atomic_write_text, get_data_paths, load_bet_rows

DEFAULT_WIX_API_BASE_URL = "https://www.wixapis.com/wix-data/v2"
DEFAULT_WIX_REPORTS_COLLECTION = "NhlDailyReports"
DEFAULT_WIX_BETS_COLLECTION = "NhlBets"
DEFAULT_WIX_INSIGHTS_COLLECTION = "insights"
DEFAULT_WIX_INSIGHTS_HERO_IMAGE_FIELD = "heroImage"
DEFAULT_WIX_INSIGHTS_HERO_IMAGE_NAME = "NHL_ANALYST_HERO_IMAGE.jpeg"
DEFAULT_WIX_MEDIA_API_BASE_URL = "https://www.wixapis.com/site-media/v1"


@dataclass(frozen=True, slots=True)
class WixCMSConfig:
    """Configuration for syncing daily reports, bets, and weekly insights to Wix CMS."""

    api_key: str = ""
    site_id: str = ""
    reports_collection: str = DEFAULT_WIX_REPORTS_COLLECTION
    bets_collection: str = DEFAULT_WIX_BETS_COLLECTION
    command: str = ""
    insights_collection: str = DEFAULT_WIX_INSIGHTS_COLLECTION
    insights_command: str = ""
    insights_publish_date_field: str = "publishDate"
    insights_title_field: str = "title"
    insights_rich_content_field: str = "richContent"
    insights_hero_image_field: str = DEFAULT_WIX_INSIGHTS_HERO_IMAGE_FIELD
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
    def is_insights_command_configured(self) -> bool:
        """Return True when the weekly Insights CMS command is configured."""
        return bool(self.insights_command)

    @property
    def is_configured(self) -> bool:
        """Return True when either the Wix REST API or command hook is configured."""
        return (
            self.is_api_configured
            or self.is_command_configured
            or self.is_insights_command_configured
        )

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
            insights_collection=(
                source.get("WIX_INSIGHTS_COLLECTION", "").strip() or DEFAULT_WIX_INSIGHTS_COLLECTION
            ),
            insights_command=source.get("WIX_INSIGHTS_CMS_COMMAND", "").strip(),
            insights_publish_date_field=(
                source.get("WIX_INSIGHTS_PUBLISH_DATE_FIELD", "").strip() or "publishDate"
            ),
            insights_title_field=(source.get("WIX_INSIGHTS_TITLE_FIELD", "").strip() or "title"),
            insights_rich_content_field=(
                source.get("WIX_INSIGHTS_RICH_CONTENT_FIELD", "").strip() or "richContent"
            ),
            insights_hero_image_field=(
                source.get("WIX_INSIGHTS_HERO_IMAGE_FIELD", "").strip()
                or DEFAULT_WIX_INSIGHTS_HERO_IMAGE_FIELD
            ),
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


def _ricos_text(text: str, decorations: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "type": "TEXT",
        "textData": {"text": text, "decorations": decorations or []},
    }


def _inline_rich_content(element: Tag, *, table_header: bool = False) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for text_node in element.descendants:
        if not isinstance(text_node, NavigableString):
            continue
        text = re.sub(r"\s+", " ", str(text_node))
        if not text:
            continue

        ancestors: list[Tag] = []
        ancestor = text_node.parent
        while isinstance(ancestor, Tag) and ancestor is not element:
            ancestors.append(ancestor)
            ancestor = ancestor.parent
        tag_names = {tag.name for tag in ancestors}
        decorations: list[dict[str, Any]] = []
        if table_header or tag_names.intersection({"b", "strong"}):
            decorations.append({"type": "BOLD", "fontWeightValue": 700})
        if "i" in tag_names or "em" in tag_names:
            decorations.append({"type": "ITALIC", "italicData": True})
        if table_header:
            decorations.append({"type": "COLOR", "colorData": {"foreground": "#FFFFFF"}})
        link = next((tag for tag in ancestors if tag.name == "a"), None)
        if link:
            href = link.get("href", "")
            parsed_url = urlsplit(href)
            if parsed_url.scheme in {"http", "https"} and parsed_url.netloc:
                decorations.append(
                    {
                        "type": "LINK",
                        "linkData": {
                            "link": {"url": href, "target": "BLANK"},
                        },
                    }
                )
        if nodes and nodes[-1]["textData"]["decorations"] == decorations:
            nodes[-1]["textData"]["text"] += text
        else:
            nodes.append(_ricos_text(text, decorations))
    return nodes


def _ricos_paragraph(element: Tag, *, table_header: bool = False) -> dict[str, Any]:
    return {
        "type": "PARAGRAPH",
        "nodes": _inline_rich_content(element, table_header=table_header),
        "paragraphData": {"textStyle": {"textAlignment": "AUTO"}},
    }


def _ricos_table(table: Tag) -> dict[str, Any] | None:
    html_rows = table.find_all("tr")
    if not html_rows:
        return None

    column_count = max(
        (len(row.find_all(["th", "td"], recursive=False)) for row in html_rows),
        default=0,
    )
    if not column_count:
        return None

    rows: list[dict[str, Any]] = []
    for row_index, html_row in enumerate(html_rows):
        html_cells = html_row.find_all(["th", "td"], recursive=False)
        is_header = row_index == 0 and bool(html_row.find_parent("thead"))
        cells: list[dict[str, Any]] = []
        for column_index in range(column_count):
            cell = html_cells[column_index] if column_index < len(html_cells) else None
            is_header_cell = is_header or (cell is not None and cell.name == "th")
            cell_data: dict[str, Any] = {
                "cellStyle": {"verticalAlignment": "MIDDLE"},
                "borderColors": {},
            }
            if is_header_cell:
                cell_data["cellStyle"]["backgroundColor"] = "#116DFF"
            paragraph = (
                _ricos_paragraph(cell, table_header=is_header_cell)
                if cell is not None
                else {"type": "PARAGRAPH", "nodes": [], "paragraphData": {}}
            )
            cells.append(
                {
                    "type": "TABLE_CELL",
                    "tableCellData": cell_data,
                    "nodes": [paragraph],
                }
            )
        rows.append({"type": "TABLE_ROW", "nodes": cells})

    width = 100 // column_count
    widths = [width] * column_count
    widths[-1] += 100 - sum(widths)
    return {
        "type": "TABLE",
        "nodes": rows,
        "tableData": {
            "dimensions": {
                "colsWidthRatio": widths,
                "colsMinWidth": [120] * column_count,
                "rowsHeight": [47] * len(rows),
            }
        },
    }


def _ricos_block(element: Tag) -> list[dict[str, Any]]:
    name = element.name.lower()
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        return [
            {
                "type": "HEADING",
                "nodes": _inline_rich_content(element),
                "headingData": {
                    "level": int(name[1]),
                    "textStyle": {"textAlignment": "AUTO"},
                },
            }
        ]
    if name == "p":
        return [_ricos_paragraph(element)]
    if name in {"ul", "ol"}:
        list_items = []
        for item in element.find_all("li", recursive=False):
            list_items.append({"type": "LIST_ITEM", "nodes": [_ricos_paragraph(item)]})
        list_type = "ORDERED_LIST" if name == "ol" else "BULLETED_LIST"
        list_data_key = "orderedListData" if name == "ol" else "bulletedListData"
        return [
            {
                "type": list_type,
                "nodes": list_items,
                list_data_key: {"indentation": 0},
            }
        ]
    if name == "blockquote":
        paragraphs = [_ricos_paragraph(child) for child in element.find_all("p", recursive=False)]
        if not paragraphs:
            paragraphs = [_ricos_paragraph(element)]
        return [
            {
                "type": "BLOCKQUOTE",
                "nodes": paragraphs,
                "blockquoteData": {"indentation": 1},
            }
        ]
    if name == "hr":
        return [
            {
                "type": "DIVIDER",
                "dividerData": {
                    "lineStyle": "SINGLE",
                    "width": "LARGE",
                    "alignment": "CENTER",
                },
            }
        ]
    if name == "pre":
        code = element.get_text()
        return [
            {
                "type": "CODE_BLOCK",
                "nodes": [_ricos_text(code)] if code else [],
                "codeBlockData": {"textStyle": {"textAlignment": "AUTO"}},
            }
        ]
    if name == "table":
        table = _ricos_table(element)
        return [table] if table else []

    blocks: list[dict[str, Any]] = []
    for child in element.children:
        if isinstance(child, Tag):
            blocks.extend(_ricos_block(child))
    return blocks


def html_to_wix_rich_content(html_content: str) -> dict[str, Any]:
    """Convert report HTML into Wix Ricos nodes for a CMS Rich Content field."""
    soup = BeautifulSoup(html_content, "html.parser")
    content_root = soup.find("main") or soup.body or soup
    blocks: list[dict[str, Any]] = []
    for child in content_root.children:
        if isinstance(child, Tag):
            blocks.extend(_ricos_block(child))
    if not blocks:
        raise ValueError("Weekly report HTML contains no supported Rich Content blocks.")

    nodes: list[dict[str, Any]] = []
    for block in blocks:
        if nodes:
            nodes.append({"type": "PARAGRAPH"})
        nodes.append(block)
    return {"nodes": nodes}


def build_weekly_insight_payload(
    date_iso: str,
    report_html: str,
    config: WixCMSConfig | None = None,
) -> dict[str, Any]:
    """Build an idempotent Wix Insights item with HTML converted to Ricos content."""
    resolved = config or WixCMSConfig.from_env()
    publish_date = datetime.strptime(date_iso, "%Y-%m-%d").replace(
        hour=12, minute=0, second=0, microsecond=0, tzinfo=UTC
    )
    title = f"NHL Weekly Edge & Refinement Report ({date_iso})"
    insight_item = {
        "_id": f"weekly_nhl_report_{date_iso.replace('-', '_')}",
        resolved.insights_publish_date_field: publish_date.isoformat().replace("+00:00", "Z"),
        resolved.insights_title_field: title,
        resolved.insights_rich_content_field: html_to_wix_rich_content(report_html),
    }
    return {
        "schemaVersion": 1,
        "date": date_iso,
        "collections": {"insights": resolved.insights_collection},
        "insightItem": insight_item,
        "sourceHtml": report_html,
    }


def write_wix_payload(payload_path: Path, payload: Mapping[str, Any]) -> Path:
    """Atomically write the Wix CMS sync payload to JSON."""
    _atomic_write_text(payload_path, json.dumps(payload, indent=2) + "\n")
    return payload_path


class WixCMSClient:
    """Client for pushing reports and bet rows to Wix Data v2 collections."""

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

    @staticmethod
    def _raise_for_status(response: requests.Response, *, redact_url: bool = False) -> None:
        try:
            response.raise_for_status()
        except requests.HTTPError as error:
            details = response.text.strip()
            if details:
                details = details[:1000]
                message = (
                    f"Wix Media upload failed with HTTP {response.status_code}"
                    if redact_url
                    else str(error)
                )
                raise requests.HTTPError(
                    f"{message} — Wix API response: {details}", response=response
                ) from error
            if redact_url:
                raise requests.HTTPError(
                    f"Wix Media upload failed with HTTP {response.status_code}", response=response
                ) from error
            raise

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
        self._raise_for_status(response)
        return response.json() if response.content else {}

    def save_insight(self, insight_item: Mapping[str, Any]) -> dict[str, Any]:
        """Insert or update a weekly report in the Wix Insights collection."""
        url = f"{self.config.api_base_url}/items/save"
        body = {
            "dataCollectionId": self.config.insights_collection,
            "dataItem": {
                "id": insight_item.get("_id"),
                "data": {key: value for key, value in insight_item.items() if key != "_id"},
            },
        }
        response = self.session.post(
            url, headers=self._headers(), json=body, timeout=REQUEST_TIMEOUT_SECONDS
        )
        self._raise_for_status(response)
        return response.json() if response.content else {}

    def upload_insights_hero_image(self, image_path: Path) -> str:
        """Upload the Insights hero image to Wix Media Manager and return its public URL."""
        mime_type = guess_type(image_path.name)[0] or "application/octet-stream"
        headers = self._headers()
        upload_response = self.session.post(
            f"{DEFAULT_WIX_MEDIA_API_BASE_URL}/files/generate-upload-url",
            headers=headers,
            json={"mimeType": mime_type, "fileName": image_path.name},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        self._raise_for_status(upload_response)
        upload_url = upload_response.json().get("uploadUrl")
        if not isinstance(upload_url, str) or not upload_url:
            raise ValueError("Wix Media Manager did not return an upload URL.")

        separator = "&" if "?" in upload_url else "?"
        uploaded_response = self.session.put(
            f"{upload_url}{separator}filename={quote(image_path.name)}",
            headers={"Content-Type": mime_type},
            data=image_path.read_bytes(),
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        self._raise_for_status(uploaded_response, redact_url=True)
        uploaded_file = uploaded_response.json().get("file", {})
        media_url = uploaded_file.get("url")
        if uploaded_file.get("mediaType") != "IMAGE" or not isinstance(media_url, str):
            raise ValueError("Wix Media Manager did not confirm an uploaded image.")
        return media_url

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
        self._raise_for_status(response)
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
        raise ValueError("Configured Wix CMS command cannot be empty.")
    env = dict(os.environ)
    env["WIX_PAYLOAD_PATH"] = str(payload_path)
    env["WIX_REPORT_DATE"] = str(payload.get("date", ""))
    env["WIX_REPORTS_COLLECTION"] = config.reports_collection
    env["WIX_BETS_COLLECTION"] = config.bets_collection
    env["WIX_INSIGHTS_COLLECTION"] = config.insights_collection
    env["WIX_INSIGHTS_PUBLISH_DATE_FIELD"] = config.insights_publish_date_field
    env["WIX_INSIGHTS_TITLE_FIELD"] = config.insights_title_field
    env["WIX_INSIGHTS_RICH_CONTENT_FIELD"] = config.insights_rich_content_field
    env["WIX_INSIGHTS_HERO_IMAGE_FIELD"] = config.insights_hero_image_field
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
    hero_image_path: Path | None = None,
    hero_image_url_path: Path | None = None,
) -> WixSyncResult:
    """Write the Wix CMS payload and sync via command hook and/or Wix Data REST API."""
    resolved = config or WixCMSConfig.from_env()
    sync_payload = dict(payload)
    if "insightItem" in sync_payload:
        sync_payload["insightItem"] = dict(sync_payload["insightItem"])
    is_weekly_insight = "insightItem" in sync_payload
    command = resolved.insights_command if is_weekly_insight else resolved.command

    if is_weekly_insight and resolved.is_api_configured and hero_image_path:
        if not hero_image_path.is_file():
            raise FileNotFoundError(f"Wix Insights hero image not found: {hero_image_path}")
        hero_image_url = ""
        if hero_image_url_path and hero_image_url_path.is_file():
            hero_image_url = hero_image_url_path.read_text(encoding="utf-8").strip()
        if not hero_image_url:
            client = WixCMSClient(resolved, session=session)
            hero_image_url = client.upload_insights_hero_image(hero_image_path)
            if hero_image_url_path:
                _atomic_write_text(hero_image_url_path, hero_image_url + "\n")
        sync_payload["insightItem"][resolved.insights_hero_image_field] = hero_image_url

    write_wix_payload(payload_path, sync_payload)
    if not command and not resolved.is_api_configured:
        required_config = (
            "WIX_INSIGHTS_CMS_COMMAND or WIX_API_KEY + WIX_SITE_ID"
            if is_weekly_insight
            else "WIX_CMS_COMMAND or WIX_API_KEY + WIX_SITE_ID"
        )
        return WixSyncResult(
            payload_path=payload_path,
            synced=False,
            mode="staged",
            message=(
                f"Staged Wix CMS payload at {payload_path}. "
                f"Set {required_config} to enable live sync."
            ),
        )

    modes: list[str] = []
    if command:
        run_wix_command(command, payload_path, sync_payload, resolved)
        modes.append("command")

    if resolved.is_api_configured:
        client = WixCMSClient(resolved, session=session)
        if is_weekly_insight:
            client.save_insight(sync_payload["insightItem"])
        else:
            client.save_daily_report(sync_payload["reportItem"])
            client.save_bets(sync_payload["betItems"])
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
        "--weekly-report-html",
        type=Path,
        help="Publish this weekly analyst HTML report to the Wix Insights collection.",
    )
    parser.add_argument(
        "--hero-image",
        type=Path,
        help="Hero image file to upload to Wix Media Manager for weekly report publishing.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if no command or Wix API credentials are configured for this payload.",
    )
    args = parser.parse_args()

    target_date = args.date or datetime.now(WORKFLOW_TIMEZONE).date().isoformat()
    paths = get_data_paths(args.data_dir)
    if args.weekly_report_html and not args.date:
        parser.error("--date is required when publishing --weekly-report-html.")

    payload_path = args.payload or (
        paths.wix_dir / f"wix_payload_weekly_{target_date.replace('-', '_')}.json"
        if args.weekly_report_html
        else paths.wix_payload_file(target_date)
    )
    config = WixCMSConfig.from_env()

    if args.weekly_report_html:
        report_html = args.weekly_report_html.read_text(encoding="utf-8")
        payload = build_weekly_insight_payload(target_date, report_html, config=config)
    elif payload_path.exists():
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

    hero_image_path = args.hero_image
    hero_image_url_path = None
    if args.weekly_report_html and not hero_image_path:
        hero_image_path = paths.root / "analyst" / DEFAULT_WIX_INSIGHTS_HERO_IMAGE_NAME
    if args.weekly_report_html:
        hero_image_url_path = paths.wix_dir / "insights_hero_image_url.txt"
    result = sync_wix_payload(
        payload,
        payload_path,
        config=config,
        hero_image_path=hero_image_path,
        hero_image_url_path=hero_image_url_path,
    )
    print(result.message)
    if args.strict and not result.synced:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
