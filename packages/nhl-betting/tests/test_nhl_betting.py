"""Unit tests for the NHL betting workflow using offline HTML fixtures."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import requests

from nhl_betting.daily import run_daily_workflow
from nhl_betting.html_report import render_daily_report_html
from nhl_betting.notes import EmailConfig, format_daily_report, send_daily_email
from nhl_betting.review import run_review_workflow
from nhl_betting.reviewer import parse_completed_game_html, review_pending_bets
from nhl_betting.scraper import (
    extract_matchup_urls,
    parse_matchup_html,
    scrape_daily_matchups,
)
from nhl_betting.storage import (
    BetRow,
    append_unique_bets,
    load_bet_rows,
    load_run_history,
)
from nhl_betting.wix_cms import (
    WixCMSClient,
    WixCMSConfig,
    build_monthly_insight_payload,
    build_weekly_insight_payload,
    sync_wix_payload,
)

SCOREBOARD_HTML = """
<html><body>
  <a class="matchup-btn-link"
     data-linkcont="nhl-scoreboard-page-pregame-matchup-click"
     href="/sport/hockey/nhl/matchup/382806">Matchup</a>
</body></html>
"""


def _build_section(
    section_class: str, linkcont: str, ou_col_index: int, rows: list[tuple[str, str]]
) -> str:
    headers = ["<th>Col</th>"] * (ou_col_index + 1)
    headers[ou_col_index] = "<th>O/U</th>"
    tr_html = ["<tr>" + "".join(headers) + "</tr>"]
    for score, ou in rows:
        cells = ["<td>x</td>"] * (ou_col_index + 1)
        cells[0] = f'<td><a data-linkcont="{linkcont}" href="#">{score}</a></td>'
        cells[ou_col_index] = f"<td>{ou}</td>"
        tr_html.append("<tr>" + "".join(cells) + "</tr>")
    return f'<section class="{section_class}"><table>' + "".join(tr_html) + "</table></section>"


MATCHUP_HTML = (
    '<html><body><h2 class="founder-heading">TB vs STL Records</h2>'
    + _build_section(
        "Hockey-h2h-section",
        "nhl-matchup-page-stats-tab-records-boxscores",
        4,
        [("3 - 2 (SO)", "u5.5"), ("4 - 3 (OT)", "o6.5"), ("10 - 1", "o5.5")]
        + [("2 - 1", "o5.5")] * 7,
    )
    + _build_section(
        "home-team-section",
        "nhl-matchup-page-stats-tab-records-team-boxscores",
        4,
        [("3 - 2 (OT)", "o5.5")] * 3 + [("4 - 1", "o5.5")] * 7,
    )
    + _build_section(
        "away-team-section",
        "nhl-matchup-page-stats-tab-records-team-boxscores",
        4,
        [("1 - 2 (SO)", "o6.5")] * 3 + [("5 - 2", "u6.5")] * 7,
    )
    + "</body></html>"
)

COMPLETED_OT_OVER_HTML = """
<html><body>
  <div class="matchup-DateTime"><span class="matchup-time">FINAL OT</span></div>
  <table>
    <tr><th>Team</th><th>1</th><th>2</th><th>3</th><th>OT</th><th>Total</th></tr>
    <tr><td>TB</td><td>1</td><td>1</td><td>1</td><td>1</td><td>4</td></tr>
    <tr><td>STL</td><td>1</td><td>2</td><td>0</td><td>0</td><td>3</td></tr>
  </table>
  <table>
    <tr><th>Team</th><th>ML</th><th>O/U  (Margin)</th><th>ATS</th></tr>
    <tr><td>TB</td><td>-130</td><td>5.5o (1.5)</td><td>-1.5</td></tr>
    <tr><td>STL</td><td>+110</td><td>5.5u</td><td>+1.5</td></tr>
  </table>
</body></html>
"""

COMPLETED_REG_UNDER_HTML = """
<html><body>
  <div class="matchup-DateTime"><span class="matchup-time">FINAL</span></div>
  <table>
    <tr><th>Team</th><th>1</th><th>2</th><th>3</th><th>Total</th></tr>
    <tr><td>BOS</td><td>1</td><td>0</td><td>0</td><td>1</td></tr>
    <tr><td>CAR</td><td>1</td><td>2</td><td>1</td><td>4</td></tr>
  </table>
  <table>
    <tr><th>Team</th><th>ML</th><th>O/U  (Margin)</th><th>ATS</th></tr>
    <tr><td>BOS</td><td>+340</td><td>6.5o</td><td>+2.5</td></tr>
    <tr><td>CAR</td><td>-440</td><td>6.5u (1.5)</td><td>-2.5 (0.5)</td></tr>
  </table>
</body></html>
"""

COMPLETED_PUSH_HTML = """
<html><body>
  <div class="matchup-DateTime"><span class="matchup-time">FINAL</span></div>
  <table>
    <tr><th>Team</th><th>1</th><th>2</th><th>3</th><th>Total</th></tr>
  </table>
  <table>
    <tr><th>Team</th><th>ML</th><th>O/U  (Margin)</th></tr>
    <tr><td>ANA</td><td>+121</td><td>7o</td></tr>
    <tr><td>TOR</td><td>-141</td><td>7u</td></tr>
  </table>
</body></html>
"""


def test_extract_and_parse_matchup_tracks_per_section_counts() -> None:
    urls = extract_matchup_urls(SCOREBOARD_HTML)
    assert urls == ["https://www.covers.com/sport/hockey/nhl/matchup/382806"]

    analysis = parse_matchup_html(MATCHUP_HTML, urls[0], "2026-12-14")
    assert analysis is not None
    assert analysis.away_team == "TB"
    assert analysis.home_team == "STL"
    assert (analysis.home_ties, analysis.away_ties, analysis.h2h_ties) == (3, 3, 2)
    assert analysis.tot_ties == 8
    assert (analysis.home_overs, analysis.away_overs, analysis.h2h_overs) == (10, 3, 9)
    assert analysis.tot_overs == 22

    rows = analysis.to_bet_rows()
    assert len(rows) == 2
    tie_row, over_row = rows

    assert tie_row.bet_type == "tie"
    assert (tie_row.home_last_ten, tie_row.away_last_ten, tie_row.h2h_last_ten) == (3, 3, 2)
    assert tie_row.win_loss == "PENDING"
    assert tie_row.bet_tier == "combo"

    assert over_row.bet_type == "over"
    assert (over_row.home_last_ten, over_row.away_last_ten, over_row.h2h_last_ten) == (10, 3, 9)
    assert over_row.win_loss == "PENDING"


def test_scraper_excludes_matchups_scheduled_after_target_date(tmp_path: Path) -> None:
    same_day_url = "https://www.covers.com/sport/hockey/nhl/matchup/382806"
    future_url = "https://www.covers.com/sport/hockey/nhl/matchup/382807"
    unknown_date_url = "https://www.covers.com/sport/hockey/nhl/matchup/382808"
    scoreboard = "".join(
        f'<a class="matchup-btn-link" '
        f'data-linkcont="nhl-scoreboard-page-pregame-matchup-click" href="{url}">Matchup</a>'
        for url in (same_day_url, future_url, unknown_date_url)
    )
    pages = {
        same_day_url: (
            '<div class="matchup-DateTime">Thursday, December 24, 2026 '
            '<span class="matchup-time">7:00 PM</span></div>' + MATCHUP_HTML
        ),
        future_url: (
            '<div class="matchup-DateTime">Saturday, December 26, 2026 '
            '<span class="matchup-time">7:00 PM</span></div>' + MATCHUP_HTML
        ),
        unknown_date_url: MATCHUP_HTML,
    }

    def fake_fetch(url: str) -> str:
        return scoreboard if "matchups?selectedDate=" in url else pages[url]

    analyses = scrape_daily_matchups(
        "2026-12-24", tmp_path, use_cache=False, delay_seconds=0, fetcher=fake_fetch
    )

    assert len(analyses) == 1
    assert analyses[0].game_url == same_day_url


def test_parse_completed_game_outcomes() -> None:
    ot_over = parse_completed_game_html(COMPLETED_OT_OVER_HTML)
    assert ot_over.is_final is True
    assert ot_over.went_to_ot_or_so is True
    assert ot_over.ou_outcome == "OVER"

    reg_under = parse_completed_game_html(COMPLETED_REG_UNDER_HTML)
    assert reg_under.is_final is True
    assert reg_under.went_to_ot_or_so is False
    assert reg_under.ou_outcome == "UNDER"

    push = parse_completed_game_html(COMPLETED_PUSH_HTML)
    assert push.is_final is True
    assert push.ou_outcome == "PUSH"


def test_over_graded_from_goal_total_and_stored_line_without_ou_cell(tmp_path: Path) -> None:
    html = """
    <html><body>
      <div class="matchup-DateTime"><span class="matchup-time">FINAL SO</span></div>
      <table>
        <tr><th>Team</th><th>1</th><th>2</th><th>3</th><th>SO</th><th>Total</th></tr>
        <tr><td>SJ</td><td>1</td><td>1</td><td>1</td><td>1</td><td>4</td></tr>
        <tr><td>VEG</td><td>2</td><td>1</td><td>0</td><td>0</td><td>3</td></tr>
      </table>
    </body></html>
    """
    url = "https://www.covers.com/sport/hockey/nhl/matchup/1"
    rows = [
        BetRow("2026-12-26", "VEG", "SJ", 7, 6, 7, "over", line="o5.5", game_url=url),
        BetRow("2026-12-26", "VEG", "SJ", 7, 6, 7, "over", line="o6", game_url=url + "2"),
    ]
    updated, _ = review_pending_bets(
        rows, "2026-12-27", tmp_path, delay_seconds=0, fetcher=lambda _u: html
    )
    assert updated[0].win_loss == "WIN"  # 6 goals; the shootout goal is excluded
    assert updated[1].win_loss == "PUSH"


def test_over_line_backfilled_from_page_and_scraped_pregame(tmp_path: Path) -> None:
    rows = [BetRow("2026-12-13", "STL", "TB", 10, 3, 9, "over", game_url="u")]
    updated, _ = review_pending_bets(
        rows,
        "2026-12-14",
        tmp_path / "cache",
        delay_seconds=0,
        fetcher=lambda _u: COMPLETED_OT_OVER_HTML,
    )
    assert updated[0].line == "o5.5"

    html = MATCHUP_HTML.replace("</body>", "<div>Over/Under: 6.5</div></body>")
    analysis = parse_matchup_html(html, "https://www.covers.com/x/1", "2026-12-14")
    assert analysis is not None
    over = [r for r in analysis.to_bet_rows() if r.bet_type == "over"]
    assert over and over[0].line == "o6.5"


def test_review_pending_bets_deduplicates_game_fetches(tmp_path: Path) -> None:
    rows = [
        BetRow(
            date="2026-12-13",
            home_team="STL",
            away_team="TB",
            home_last_ten=3,
            away_last_ten=3,
            h2h_last_ten=2,
            bet_type="tie",
            game_url="https://www.covers.com/sport/hockey/nhl/matchup/382806",
        ),
        BetRow(
            date="2026-12-13",
            home_team="STL",
            away_team="TB",
            home_last_ten=10,
            away_last_ten=3,
            h2h_last_ten=9,
            bet_type="over",
            game_url="https://www.covers.com/sport/hockey/nhl/matchup/382806",
        ),
    ]
    fetched_urls: list[str] = []

    def fake_fetch(url: str) -> str:
        fetched_urls.append(url)
        return COMPLETED_OT_OVER_HTML

    updated_all, changed = review_pending_bets(
        rows, "2026-12-14", tmp_path / "cache", delay_seconds=0, fetcher=fake_fetch
    )

    assert len(fetched_urls) == 1
    assert len(changed) == 2
    assert updated_all[0].win_loss == "WIN"
    assert updated_all[1].win_loss == "WIN"


def test_daily_workflow_blocks_duplicate_run_and_writes_worksheet(
    tmp_path: Path, monkeypatch
) -> None:
    data_dir = tmp_path / "data"
    fetch_count = 0

    def fake_scrape(date_iso, cache_dir, *, use_cache=True, delay_seconds=2.0, fetcher=None):
        nonlocal fetch_count
        fetch_count += 1
        analysis = parse_matchup_html(
            MATCHUP_HTML, "https://www.covers.com/sport/hockey/nhl/matchup/382806", date_iso
        )
        assert analysis is not None
        return [analysis]

    monkeypatch.setattr("nhl_betting.daily.scrape_daily_matchups", fake_scrape)

    assert run_daily_workflow(date_iso="2026-12-14", data_dir=data_dir, skip_note=True) == 0
    assert run_daily_workflow(date_iso="2026-12-14", data_dir=data_dir, skip_note=True) == 0
    assert fetch_count == 1

    assert (
        run_daily_workflow(
            date_iso="2026-12-14",
            data_dir=data_dir,
            force_refresh=True,
            skip_note=True,
        )
        == 0
    )
    assert fetch_count == 2

    saved_rows = load_bet_rows(data_dir / "bets.csv")
    assert len(saved_rows) == 2
    assert (data_dir / "reports" / "NHL_REPORT_2026_12_14.txt").exists()


def test_daily_workflow_deletes_previous_report_on_new_generation(
    tmp_path: Path, monkeypatch
) -> None:
    data_dir = tmp_path / "data"
    unrelated_file = data_dir / "reports" / "notes.txt"
    unrelated_file.parent.mkdir(parents=True, exist_ok=True)
    unrelated_file.write_text("keep me", encoding="utf-8")

    def fake_scrape(date_iso, cache_dir, *, use_cache=True, delay_seconds=2.0, fetcher=None):
        analysis = parse_matchup_html(
            MATCHUP_HTML, "https://www.covers.com/sport/hockey/nhl/matchup/382806", date_iso
        )
        assert analysis is not None
        return [analysis]

    monkeypatch.setattr("nhl_betting.daily.scrape_daily_matchups", fake_scrape)

    assert run_daily_workflow(date_iso="2026-12-14", data_dir=data_dir, skip_note=True) == 0
    first_report = data_dir / "reports" / "NHL_REPORT_2026_12_14.txt"
    assert first_report.exists()

    assert run_daily_workflow(date_iso="2026-12-15", data_dir=data_dir, skip_note=True) == 0
    second_report = data_dir / "reports" / "NHL_REPORT_2026_12_15.txt"
    assert second_report.exists()
    assert not first_report.exists()
    assert unrelated_file.exists()

    # Re-running the same date from cache must keep that date's report intact.
    assert (
        run_daily_workflow(
            date_iso="2026-12-15", data_dir=data_dir, from_cache=True, skip_note=True
        )
        == 0
    )
    assert second_report.exists()


def test_review_workflow_updates_csv_and_report_formats(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    csv_path = data_dir / "bets.csv"
    append_unique_bets(
        csv_path,
        [
            BetRow(
                date="2026-12-13",
                home_team="CAR",
                away_team="BOS",
                home_last_ten=4,
                away_last_ten=3,
                h2h_last_ten=2,
                bet_type="tie",
                game_url="https://www.covers.com/sport/hockey/nhl/matchup/382803",
            )
        ],
    )

    monkeypatch.setattr(
        "nhl_betting.reviewer.requests.Session.get",
        lambda self, url, **kwargs: type(
            "Resp", (), {"text": COMPLETED_REG_UNDER_HTML, "raise_for_status": lambda s: None}
        )(),
    )

    assert run_review_workflow(before_date_iso="2026-12-14", data_dir=data_dir) == 0
    reviewed = load_bet_rows(csv_path)
    assert reviewed[0].win_loss == "LOSS"

    analysis = parse_matchup_html(
        MATCHUP_HTML, "https://www.covers.com/sport/hockey/nhl/matchup/382806", "2026-12-14"
    )
    assert analysis is not None
    report_txt, note_html = format_daily_report("2026-12-14", [analysis], reviewed)
    assert "PREVIOUS DAY REVIEW:" in report_txt
    assert "BOS @ CAR (TIE): LOSS" in report_txt
    assert "<h1>*NHL DAILY REPORT*</h1>" in note_html


def test_email_config_validation_and_smtp_send(monkeypatch) -> None:
    with pytest.raises(ValueError, match="SMTP_HOST"):
        EmailConfig.from_env({})

    cfg = EmailConfig.from_env(
        {
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_USERNAME": "bot@example.com",
            "SMTP_PASSWORD": "secret",
            "EMAIL_TO": "a@example.com, b@example.com",
        }
    )
    assert cfg.email_from == "bot@example.com"
    assert cfg.email_to == ("a@example.com", "b@example.com")
    assert cfg.use_ssl is False

    events: list[tuple[str, object]] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int = 30) -> None:
            events.append(("init", (host, port, timeout)))

        def __enter__(self) -> FakeSMTP:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> None:
            events.append(("ehlo", None))

        def starttls(self, context: object = None) -> None:
            events.append(("starttls", context is not None))

        def login(self, username: str, password: str) -> None:
            events.append(("login", (username, password)))

        def send_message(self, msg) -> None:
            events.append(("send_message", msg))

    monkeypatch.setattr("nhl_betting.notes.smtplib.SMTP", FakeSMTP)
    sent = send_daily_email("2026-12-14", "Plain report", "<h1>HTML</h1>", config=cfg)

    assert sent["Subject"] == "NHL Daily Report - 2026-12-14"
    assert sent["To"] == "a@example.com, b@example.com"
    assert ("starttls", True) in events
    assert ("login", ("bot@example.com", "secret")) in events
    assert sent.get_body(preferencelist=("plain",)).get_content().strip() == "Plain report"
    assert "<h1>HTML</h1>" in sent.get_body(preferencelist=("html",)).get_content()


def test_daily_workflow_writes_branded_html_report(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    append_unique_bets(
        data_dir / "bets.csv",
        [
            BetRow(
                date="2026-12-13",
                home_team="CLB",
                away_team="MON",
                home_last_ten=6,
                away_last_ten=9,
                h2h_last_ten=6,
                bet_type="over",
                line="o5.5",
                win_loss="WIN",
                bet_tier="over",
            ),
            BetRow(
                date="2026-12-13",
                home_team="CAR",
                away_team="PIT",
                home_last_ten=4,
                away_last_ten=3,
                h2h_last_ten=4,
                bet_type="tie",
                win_loss="LOSS",
                bet_tier="combo",
            ),
            BetRow(
                date="2026-12-13",
                home_team="TOR",
                away_team="ANA",
                home_last_ten=7,
                away_last_ten=6,
                h2h_last_ten=5,
                bet_type="over",
                line="",
                win_loss="PUSH",
                bet_tier="over",
            ),
        ],
    )

    def fake_scrape(date_iso, cache_dir, *, use_cache=True, delay_seconds=2.0, fetcher=None):
        analysis = parse_matchup_html(
            MATCHUP_HTML, "https://www.covers.com/sport/hockey/nhl/matchup/382806", date_iso
        )
        assert analysis is not None
        return [analysis]

    monkeypatch.setattr("nhl_betting.daily.scrape_daily_matchups", fake_scrape)
    assert run_daily_workflow(date_iso="2026-12-14", data_dir=data_dir, skip_note=True) == 0

    latest = data_dir / "site" / "index.html"
    dated = data_dir / "site" / "reports" / "NHL_DAILY_REPORT_2026_12_14.html"
    assert latest.exists()
    assert dated.exists()
    content = latest.read_text(encoding="utf-8")
    assert "KOSTY" in content
    assert '<svg class="ticket-logo"' in content
    assert 'aria-label="Kosty Covers logo"' in content
    assert "text-transform: uppercase; color: #ddffff;" in content
    assert "logo-placeholder" not in content
    assert "DATE: 2026-12-14" in content
    assert "TB vs STL" in content
    assert "Ties: 8 (H:3, A:3, H2H:2)" in content
    assert "Overs: 22 (H:10, A:3, H2H:9)" in content
    assert '<div class="pick">Bet Combo Tie</div>' in content
    assert "Total Tie Combo Games:</span><span>1" in content
    assert '<div class="section-heading">Yesterday\'s Picks</div>' in content
    assert '<section class="results">' in content
    assert "MON @ CLB" in content
    assert "(o5.5)" in content
    assert '<span class="result-outcome">W</span>' in content
    assert "PIT @ CAR" in content
    assert "(TIE)" in content
    assert '<span class="result-outcome">L</span>' in content
    assert "ANA @ TOR" in content
    assert "(OVER)" in content
    assert '<span class="result-outcome">P</span>' in content

    history = load_run_history(data_dir / "state" / "run_history.json")
    assert history["2026-12-14"]["email_sent"] is False
    assert "wix_synced" not in history["2026-12-14"]


def test_daily_html_renderer_escapes_dynamic_report_content() -> None:
    analysis = parse_matchup_html(
        MATCHUP_HTML,
        "https://www.covers.com/sport/hockey/nhl/matchup/382806",
        "2026-12-14",
    )
    assert analysis is not None
    analysis.matchup_label = "TB <script> vs STL"
    reviewed = [
        BetRow(
            date="2026-12-13",
            home_team="STL<script>",
            away_team="TB",
            home_last_ten=3,
            away_last_ten=3,
            h2h_last_ten=2,
            bet_type="tie",
            win_loss="WIN",
        )
    ]

    content = render_daily_report_html("2026-12-14", [analysis], reviewed)
    assert "TB &lt;script&gt; vs STL" in content
    assert "TB @ STL&lt;script&gt;" in content
    assert "<script>" not in content

    empty_content = render_daily_report_html("2026-12-14", [analysis])
    assert "No picks graded yesterday." in empty_content


def test_weekly_wix_sync_converts_html_to_rich_content_and_saves_insight(
    tmp_path: Path,
) -> None:
    report_html = """
    <html><body><main>
      <h1>Weekly Report</h1>
      <p>Summary with <strong>bold</strong> and
        <a href="https://example.com/report">a source</a>.</p>
      <ul><li>First point</li><li>Second point</li></ul>
      <div class="table-scroll"><table>
        <thead><tr><th>Market</th><th>Result</th></tr></thead>
        <tbody><tr><td>Tie</td><td>WIN</td></tr></tbody>
      </table></div>
    </main></body></html>
    """
    payload = build_weekly_insight_payload("2026-12-24", report_html)
    insight_item = payload["insightItem"]
    rich_nodes = insight_item["richContent"]["nodes"]
    content_blocks = [
        node for node in rich_nodes if node["type"] != "PARAGRAPH" or node.get("nodes")
    ]

    assert payload["collections"]["insights"] == "insights"
    assert insight_item["publishDate"] == "2026-12-24T12:00:00Z"
    assert insight_item["title"] == "NHL Weekly Edge & Refinement Report (2026-12-24)"
    assert "heroImage" not in insight_item
    assert [node["type"] for node in content_blocks] == [
        "HEADING",
        "PARAGRAPH",
        "BULLETED_LIST",
        "TABLE",
    ]
    paragraph_text = content_blocks[1]["nodes"]
    assert paragraph_text[1]["textData"]["decorations"] == [
        {"type": "BOLD", "fontWeightValue": 700}
    ]
    assert paragraph_text[3]["textData"]["decorations"][0]["type"] == "LINK"
    table = content_blocks[-1]
    assert table["nodes"][0]["nodes"][0]["type"] == "TABLE_CELL"
    assert table["nodes"][0]["nodes"][0]["nodes"][0]["nodes"][0]["type"] == "TEXT"

    marker = tmp_path / "insights_command.json"
    hook_script = tmp_path / "wix_insights_hook.py"
    hook_script.write_text(
        "import json, os, pathlib, sys\n"
        f"pathlib.Path({str(marker)!r}).write_text("
        "json.dumps({'collection': os.environ['WIX_INSIGHTS_COLLECTION'], "
        "'date_field': os.environ['WIX_INSIGHTS_PUBLISH_DATE_FIELD'], "
        "'rich_content_type': json.loads(sys.stdin.read())['insightItem']['richContent']"
        "['nodes'][0]['type']}), encoding='utf-8')\n",
        encoding="utf-8",
    )

    posted: list[dict] = []

    class FakeResp:
        content = b"{}"

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"ok": True}

    class FakeSession:
        def post(self, url: str, *, headers: dict, json: dict, timeout: int):
            posted.append(json)
            return FakeResp()

    config = WixCMSConfig(
        api_key="wix-secret",
        site_id="site-123",
        insights_command=f"{sys.executable} {hook_script}",
    )
    payload_path = tmp_path / "weekly-wix-payload.json"
    result = sync_wix_payload(
        payload,
        payload_path,
        config=config,
        session=FakeSession(),  # type: ignore[arg-type]
    )

    assert result.synced is True
    assert result.mode == "command+api"
    assert json.loads(marker.read_text(encoding="utf-8")) == {
        "collection": "insights",
        "date_field": "publishDate",
        "rich_content_type": "HEADING",
    }
    assert len(posted) == 1
    assert posted[0]["dataCollectionId"] == "insights"
    assert posted[0]["dataItem"]["data"]["richContent"] == insight_item["richContent"]
    assert posted[0]["dataItem"]["id"] == insight_item["_id"]
    assert "_id" not in posted[0]["dataItem"]["data"]


def test_wix_api_errors_include_response_details() -> None:
    class FakeResp:
        text = '{"message":"API key lacks permission"}'
        status_code = 403

        def raise_for_status(self) -> None:
            raise requests.HTTPError(
                "403 Client Error for url: https://upload.example/private-upload-path"
            )

    with pytest.raises(requests.HTTPError, match="API key lacks permission"):
        WixCMSClient._raise_for_status(FakeResp())  # type: ignore[arg-type]
    with pytest.raises(requests.HTTPError, match="Wix Media upload failed") as error:
        WixCMSClient._raise_for_status(FakeResp(), redact_url=True)  # type: ignore[arg-type]
    assert "private-upload-path" not in str(error.value)


def test_weekly_wix_sync_uploads_and_caches_hero_image(tmp_path: Path) -> None:
    report_html = "<html><body><main><h1>Weekly</h1><p>Report</p></main></body></html>"
    payload = build_weekly_insight_payload("2026-12-24", report_html)
    hero_image = tmp_path / "NHL_ANALYST_HERO_IMAGE.jpeg"
    hero_image.write_bytes(b"jpeg-bytes")
    cache_path = tmp_path / "insights_hero_image_url.txt"
    posted: list[tuple[str, dict]] = []
    uploaded: list[tuple[str, bytes]] = []

    class FakeResp:
        content = b"{}"

        def __init__(self, value: dict) -> None:
            self.value = value

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self.value

    class FakeSession:
        def post(self, url: str, *, headers: dict, json: dict, timeout: int):
            posted.append((url, json))
            if url.endswith("/generate-upload-url"):
                return FakeResp({"uploadUrl": "https://upload.example/file"})
            return FakeResp({"ok": True})

        def put(self, url: str, *, headers: dict, data: bytes, timeout: int):
            uploaded.append((url, data))
            return FakeResp(
                {
                    "file": {
                        "url": "https://static.wixstatic.com/media/hero.jpg",
                        "mediaType": "IMAGE",
                    }
                }
            )

    session = FakeSession()
    config = WixCMSConfig(api_key="wix-secret", site_id="site-123")
    payload_path = tmp_path / "weekly-wix-payload.json"
    result = sync_wix_payload(
        payload,
        payload_path,
        config=config,
        session=session,  # type: ignore[arg-type]
        hero_image_path=hero_image,
        hero_image_url_path=cache_path,
    )

    assert result.synced is True
    assert len(posted) == 2
    assert posted[0][0].endswith("/generate-upload-url")
    assert uploaded[0][0] == "https://upload.example/file?filename=NHL_ANALYST_HERO_IMAGE.jpeg"
    assert uploaded[0][1] == b"jpeg-bytes"
    assert posted[1][1]["dataItem"]["data"]["heroImage"] == (
        "https://static.wixstatic.com/media/hero.jpg"
    )
    saved_payload = json.loads(payload_path.read_text(encoding="utf-8"))
    assert saved_payload["insightItem"]["richContent"]["nodes"][0]["type"] == "HEADING"
    assert saved_payload["insightItem"]["heroImage"] == cache_path.read_text().strip()

    second_payload = build_weekly_insight_payload("2026-12-24", report_html)
    sync_wix_payload(
        second_payload,
        payload_path,
        config=config,
        session=session,  # type: ignore[arg-type]
        hero_image_path=hero_image,
        hero_image_url_path=cache_path,
    )
    assert len(posted) == 3
    assert len(uploaded) == 1


def test_monthly_insight_payload_has_distinct_id_and_title() -> None:
    html = "<html><body><main><h1>Monthly</h1></main></body></html>"
    monthly = build_monthly_insight_payload("2026-12-26", html)["insightItem"]
    weekly = build_weekly_insight_payload("2026-12-26", html)["insightItem"]

    assert monthly["_id"] == "monthly_nhl_report_2026_12_26"
    assert monthly["title"] == "NHL Monthly Analysis & Weekly Audit Report (2026-12-26)"
    assert monthly["_id"] != weekly["_id"]
