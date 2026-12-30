"""Offline unit tests for the weekly NHL Analyst module."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import my_agent.nhl_analyst.analyst as analyst_module
from my_agent.nhl_analyst.analyst import run_weekly_analysis
from my_agent.nhl_analyst.analytics import (
    load_analyst_bet_rows,
    rolling_drift,
    run_challenger_backtest,
    simulate_round_robin,
    slice_by_division,
    slice_by_thresholds,
    summarize_overall,
)
from my_agent.nhl_analyst.scraper import enrich_matchup_contexts, parse_matchup_context_html

SAMPLE_COVERS_HTML = """
<html><body>
  <h2 class="founder-heading">UTAH vs COL Records</h2>
  <div class="matchup-DateTime"><span class="matchup-time">FINAL OT</span></div>
  <table>
    <tr><th>Team</th><th>Record</th><th>ATS</th><th>O/U</th><th>Away</th><th>Home</th></tr>
    <tr><td>UTAH</td><td>18-13-3</td><td>11-23-0</td><td>19-15-0</td><td>9-10-1</td><td>9-3-2</td></tr>
    <tr><td>COL</td><td>20-9-3</td><td>19-13-0</td><td>19-13-0</td><td>10-7-1</td><td>10-2-2</td></tr>
  </table>
  <table>
    <tr><th>Player</th><th>POS</th><th>Status</th><th>Date</th><th>Note</th></tr>
    <tr>
      <td>M. Sergachev</td><td>D</td><td>Out - Lower Body (Nov 29)</td>
      <td>Nov 29</td><td>Expand</td>
    </tr>
  </table>
  <table>
    <tr><th>Player</th><th>POS</th><th>Status</th><th>Date</th><th>Note</th></tr>
    <tr><td>A. Lehkonen</td><td>LW</td><td>Day-to-day</td><td>Dec 14</td><td>Expand</td></tr>
  </table>
  <table>
    <tr><th>POS</th><th>#</th><th>Player</th></tr>
    <tr><td>C</td><td>8</td><td>Nick Schmaltz</td></tr>
    <tr><td>RW</td><td>9</td><td>Clayton Keller</td></tr>
  </table>
  <table>
    <tr><th>POS</th><th>#</th><th>Player</th></tr>
    <tr><td>G</td><td>70</td><td>Karel Vejmelka</td></tr>
  </table>
  <table>
    <tr><th>POS</th><th>#</th><th>Player</th></tr>
    <tr><td>C</td><td>29</td><td>Nathan MacKinnon</td></tr>
  </table>
  <table>
    <tr>
      <th></th><th>Date</th><th>Score</th><th>W/L</th>
      <th>GA</th><th>SA</th><th>SV%</th><th>SO</th><th>ML</th><th>O/U</th>
    </tr>
    <tr>
      <td>K.Vejmelka</td><td>Dec 12</td><td>CHI 1 - UTAH 7</td><td>W</td>
      <td>1</td><td>19</td><td>.947</td><td>-</td><td>W -218</td><td>o6.5</td>
    </tr>
  </table>
  <table>
    <tr><th>Utah Goaltenders</th><th>Name</th><th>S</th><th>SV</th><th>SV%</th><th>WL</th></tr>
    <tr><td></td><td>Karel Vejmelka</td><td>559</td><td>492</td><td>0.880</td><td>12-8-2</td></tr>
  </table>
  <table>
    <tr><th>OFFENSE</th><th>Stat</th><th>DEFENSE</th></tr>
    <tr><td>3.38</td><td>Total</td><td>2.75</td></tr>
  </table>
  <table>
    <tr><th>POWERPLAY</th><th>Stat</th><th>PENALTY KILL</th></tr>
    <tr><td>28.04</td><td>PP % vs. PK %</td><td>82.80</td></tr>
  </table>
  <table>
    <tr><th>Team</th><th>ML</th><th>O/U (Margin)</th></tr>
    <tr><td>UTAH</td><td>+155</td><td>6.5o (0.5)</td></tr>
    <tr><td>COL</td><td>-180</td><td>6.5u</td></tr>
  </table>
  <table>
    <tr><th>Team</th><th>1</th><th>2</th><th>3</th><th>OT</th><th>Total</th></tr>
    <tr><td>UTAH</td><td>1</td><td>1</td><td>1</td><td>0</td><td>3</td></tr>
    <tr><td>COL</td><td>1</td><td>1</td><td>1</td><td>1</td><td>4</td></tr>
  </table>
</body></html>
"""


def _write_bets_csv(path: Path, rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "date",
                "home_team",
                "away_team",
                "home_last_ten",
                "away_last_ten",
                "h2h_last_ten",
                "bet_type",
                "win_loss",
                "bet_tier",
                "game_url",
                "result_detail",
            ]
        )
        writer.writerows(rows)


def test_parse_and_cache_matchup_context(tmp_path: Path) -> None:
    betting_cache = tmp_path / "betting_cache"
    analyst_cache = tmp_path / "analyst_cache"
    cached_page = betting_cache / "2026-12-14" / "382810_pregame.html"
    cached_page.parent.mkdir(parents=True, exist_ok=True)
    cached_page.write_text(SAMPLE_COVERS_HTML, encoding="utf-8")

    fetch_calls: list[str] = []

    def fake_fetch(url: str) -> str:
        fetch_calls.append(url)
        return SAMPLE_COVERS_HTML

    entries = [
        ("2026-12-14", "https://www.covers.com/sport/hockey/nhl/matchup/382810"),
        ("2026-12-15", "https://www.covers.com/sport/hockey/nhl/matchup/382819"),
        ("2026-12-15", "https://www.covers.com/sport/hockey/nhl/matchup/382819"),
    ]
    contexts = enrich_matchup_contexts(
        entries,
        analyst_cache,
        betting_cache_dir=betting_cache,
        allow_network=True,
        delay_seconds=0,
        fetcher=fake_fetch,
    )

    assert len(contexts) == 2
    assert fetch_calls == ["https://www.covers.com/sport/hockey/nhl/matchup/382819"]

    ctx = contexts["https://www.covers.com/sport/hockey/nhl/matchup/382810"]
    assert ctx.away_team == "UTAH"
    assert ctx.home_team == "COL"
    assert len(ctx.team_records) == 2
    assert len(ctx.injuries) == 2
    assert any(s.player == "Nick Schmaltz" and s.team_side == "away" for s in ctx.starters)
    assert any(s.player == "Nathan MacKinnon" and s.team_side == "home" for s in ctx.starters)
    assert ctx.recent_goalies[0].goalie == "K.Vejmelka"
    assert ctx.odds_snapshot["UTAH_ml"] == "+155"
    assert ctx.final_scores == {"UTAH": "3", "COL": "4"}
    assert (analyst_cache / "2026-12-14" / "382810_context.json").is_file()

    # Second run loads purely from analyst JSON cache without network fetches.
    contexts_cached = enrich_matchup_contexts(
        entries,
        analyst_cache,
        allow_network=False,
    )
    assert len(contexts_cached) == 2
    assert parse_matchup_context_html(SAMPLE_COVERS_HTML, entries[0][1], "2026-12-14").status == (
        "FINAL OT"
    )


def test_analytics_slices_round_robin_and_challenger(tmp_path: Path) -> None:
    csv_path = tmp_path / "bets.csv"
    _write_bets_csv(
        csv_path,
        [
            # Slate 1 (2026-12-15): 3 tie qualifiers, 2 wins -> 3x 2-leg (1 hit), 1x 3-leg (0 hits)
            ["2026-12-15", "COL", "UTAH", 4, 3, 2, "tie", "WIN", "combo", "u1", "FINAL OT"],
            ["2026-12-15", "TOR", "BOS", 3, 3, 2, "tie", "WIN", "combo", "u2", "FINAL SO"],
            ["2026-12-15", "CAR", "PIT", 2, 2, 4, "tie", "LOSS", "combo", "u3", "FINAL"],
            # Slate 2 (2026-12-16): 2 tie qualifiers, 0 wins -> 1 x 2-leg (0 hits)
            ["2026-12-16", "EDM", "NYR", 4, 4, 3, "tie", "LOSS", "combo+single", "u4", "FINAL"],
            ["2026-12-16", "FLA", "TB", 2, 3, 3, "tie", "LOSS", "combo", "u5", "FINAL"],
            # Over bets
            [
                "2026-12-16",
                "EDM",
                "VAN",
                7,
                7,
                5,
                "over",
                "WIN",
                "over",
                "u4",
                "FINAL | 6.5o (1.5)",
            ],
            [
                "2026-12-17",
                "BOS",
                "NYI",
                5,
                5,
                8,
                "over",
                "LOSS",
                "over",
                "u6",
                "FINAL | 6.5u (1.5)",
            ],
        ],
    )

    rows = load_analyst_bet_rows(csv_path)
    overall = summarize_overall(rows)
    assert overall["tie"]["wins"] == 2
    assert overall["tie"]["losses"] == 3
    assert overall["over"]["wins"] == 1
    assert overall["over"]["losses"] == 1

    slices = slice_by_thresholds(rows)
    assert slices["tie_by_total_count"]["8"]["wins"] == 1
    assert slices["tie_by_total_count"]["9"]["wins"] == 1
    assert slices["recency_vs_h2h_split"]["tie"]["recent_heavy_ha_gte_6"]["wins"] == 2

    div = slice_by_division(rows)
    assert div["tie"]["division"]["decided"] == 4  # COL/UTAH, TOR/BOS, CAR/PIT, FLA/TB
    assert div["tie"]["inter_conference"]["decided"] == 1  # EDM/NYR

    rr = simulate_round_robin(rows, leg_sizes=(2, 3), tie_decimal=4.0, stake_per_combo=1.0)
    two_leg = rr["by_leg_size"]["2_leg"]
    assert two_leg["slates_played"] == 2
    assert two_leg["total_combos"] == 4  # C(3,2) + C(2,2)
    assert two_leg["winning_combos"] == 1
    assert two_leg["net_profit_units"] == 12.0  # 16.0 return - 4.0 staked

    three_leg = rr["by_leg_size"]["3_leg"]
    assert three_leg["slates_played"] == 1
    assert three_leg["total_combos"] == 1
    assert three_leg["winning_combos"] == 0
    assert three_leg["net_profit_units"] == -1.0

    drift = rolling_drift(rows, window_days=2, anchor_date="2026-12-17")
    assert drift["window_start"] == "2026-12-16"
    assert drift["recent"]["tie"]["losses"] == 2

    challenger = run_challenger_backtest(rows, min_recent_ties=6, division_only=True)
    assert challenger["tie"]["champion"]["decided"] == 5
    assert challenger["tie"]["challenger"]["decided"] == 2
    assert challenger["tie"]["challenger"]["wins"] == 2


def test_run_weekly_analysis_with_mock_agent_and_no_llm(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    csv_path = data_dir / "bets.csv"
    _write_bets_csv(
        csv_path,
        [
            [
                "2026-12-14",
                "COL",
                "UTAH",
                4,
                3,
                2,
                "tie",
                "WIN",
                "combo",
                "https://www.covers.com/sport/hockey/nhl/matchup/382810",
                "FINAL OT",
            ],
            [
                "2026-12-14",
                "TOR",
                "BOS",
                3,
                3,
                2,
                "tie",
                "WIN",
                "combo",
                "https://www.covers.com/sport/hockey/nhl/matchup/382811",
                "FINAL SO",
            ],
        ],
    )
    cached_page = data_dir / "cache" / "2026-12-14" / "382810_pregame.html"
    cached_page.parent.mkdir(parents=True, exist_ok=True)
    cached_page.write_text(SAMPLE_COVERS_HTML, encoding="utf-8")

    class _FakeInteractions:
        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []
            self._responses = [
                SimpleNamespace(
                    id="a-1",
                    steps=[
                        SimpleNamespace(
                            type="function_call",
                            id="call-1",
                            name="simulate_round_robin_legs",
                            arguments={"leg_sizes": [2]},
                        ),
                        SimpleNamespace(
                            type="function_call",
                            id="call-2",
                            name="inspect_game_context",
                            arguments={"date": "2026-12-14", "team": "COL"},
                        ),
                    ],
                    output_text=None,
                ),
                SimpleNamespace(
                    id="a-2",
                    steps=[],
                    output_text=(
                        "## Executive Edge Summary\n"
                        "2-leg ties hit 1 of 1 combos (+15.0u).\n\n"
                        "<script>alert('unsafe')</script>"
                    ),
                ),
            ]

        def create(self, **kwargs: Any) -> SimpleNamespace:
            self.calls.append(kwargs)
            return self._responses.pop(0)

    fake_client = SimpleNamespace(interactions=_FakeInteractions())
    result = run_weekly_analysis(
        bets_csv=csv_path,
        output_dir=data_dir / "analyst",
        analyst_cache_dir=data_dir / "analyst" / "cache",
        betting_cache_dir=data_dir / "cache",
        date_iso="2026-12-21",
        allow_scrape=False,
        use_llm=True,
        client=fake_client,  # type: ignore[arg-type]
    )

    assert result.used_llm is True
    assert result.rows_analyzed == 2
    assert result.contexts_enriched == 1
    assert result.report_path.is_file()
    assert result.report_html_path.is_file()
    assert result.snapshot_path.is_file()
    assert "Executive Edge Summary" in result.report_markdown
    assert "Deterministic Telemetry Appendix" in result.report_markdown
    html_report = result.report_html_path.read_text(encoding="utf-8")
    assert "<h2>Executive Edge Summary</h2>" in html_report
    assert "<script>" not in html_report
    assert "&lt;script&gt;alert(&#x27;unsafe&#x27;)&lt;/script&gt;" in html_report
    assert '<div class="table-scroll">' in html_report

    tool_results = fake_client.interactions.calls[1]["input"]
    rr_payload = json.loads(tool_results[0]["result"][0]["text"])
    ctx_payload = json.loads(tool_results[1]["result"][0]["text"])
    assert rr_payload["combined"]["net_profit_units"] == 15.0
    assert ctx_payload["context"]["final_scores"] == {"UTAH": "3", "COL": "4"}

    # Verify --no-llm mode works offline without any Gemini client.
    no_llm_result = run_weekly_analysis(
        bets_csv=csv_path,
        output_dir=data_dir / "analyst",
        analyst_cache_dir=data_dir / "analyst" / "cache",
        betting_cache_dir=data_dir / "cache",
        date_iso="2026-12-22",
        allow_scrape=False,
        use_llm=False,
    )
    assert no_llm_result.used_llm is False
    assert "Deterministic Telemetry Appendix" in no_llm_result.report_markdown


def test_run_weekly_analysis_degrades_when_llm_raises(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    csv_path = data_dir / "bets.csv"
    _write_bets_csv(
        csv_path,
        [
            [
                "2026-12-14",
                "COL",
                "UTAH",
                4,
                3,
                2,
                "tie",
                "WIN",
                "combo",
                "https://www.covers.com/sport/hockey/nhl/matchup/382810",
                "FINAL OT",
            ],
        ],
    )

    class _UnavailableAgent:
        def ask(self, prompt: str) -> str:
            raise RuntimeError("LLM unavailable")

    monkeypatch.setattr(
        analyst_module,
        "build_analyst_agent",
        lambda *args, **kwargs: _UnavailableAgent(),
    )

    result = run_weekly_analysis(
        bets_csv=csv_path,
        output_dir=data_dir / "analyst",
        analyst_cache_dir=data_dir / "analyst" / "cache",
        betting_cache_dir=data_dir / "cache",
        date_iso="2026-12-21",
        allow_scrape=False,
        use_llm=True,
    )

    assert result.used_llm is False
    assert "LLM synthesis unavailable" in result.report_markdown
    assert "Deterministic Telemetry Appendix" in result.report_markdown


def test_feedback_addendum_groups_active_entries(tmp_path):
    import json

    from my_agent.nhl_analyst.feedback import load_feedback, render_feedback_addendum

    path = tmp_path / "feedback.json"
    path.write_text(
        json.dumps(
            {
                "entries": [
                    {"id": "a", "category": "Style", "note": "Be brief."},
                    {"id": "b", "category": "style", "note": "Be fun."},
                    {"id": "c", "category": "content", "note": "Retired.", "active": False},
                ]
            }
        )
    )
    entries = load_feedback(path)
    text = render_feedback_addendum(entries)
    assert [e.id for e in entries] == ["a", "b"]
    assert "- style:" in text and "Be brief." in text and "Retired." not in text
    assert load_feedback(tmp_path / "missing.json") == []


def test_allocated_round_robin_splits_budget_across_combos():
    from my_agent.nhl_analyst.analytics import AnalystBetRow, simulate_allocated_round_robin

    rows = [
        AnalystBetRow("2026-12-01", "BOS", "TOR", 4, 4, 4, "tie", result, "", "", "")
        for result in ("WIN", "WIN", "LOSS", "LOSS")
    ]
    out = simulate_allocated_round_robin(rows, tie_decimal=4.0)
    two = out["by_tier"]["2_leg"]
    assert two["total_staked_units"] == 0.65
    assert two["total_return_units"] == round(0.65 / 6 * 16, 3)
    assert out["by_tier"]["3_leg"]["total_return_units"] == 0.0
    assert out["by_tier"]["N_leg"]["total_staked_units"] == 0.1


def test_allocation_keys_tolerate_llm_formats():
    import pytest

    from my_agent.nhl_analyst.analytics import normalize_allocation

    assert normalize_allocation({'"2"': 0.5, "3-leg": 0.3, "n_leg": 0.2}) == {
        "2": 0.5,
        "3": 0.3,
        "N": 0.2,
    }
    with pytest.raises(ValueError):
        normalize_allocation({"abc": 1})


def test_add_feedback_appends_active_dated_entry(tmp_path):
    from datetime import date

    from my_agent.nhl_analyst.feedback import add_feedback, load_feedback

    path = tmp_path / "feedback.json"
    add_feedback(path, "Style", "A", today=date(2026, 1, 2))
    entry = add_feedback(path, "style", " B ", today=date(2026, 1, 3))
    other = add_feedback(path, "tone", "C")
    assert (entry.id, entry.added, entry.active, entry.note) == (
        "style-002",
        "2026-01-03",
        True,
        "B",
    )
    assert other.id == "tone-001"
    assert [e.id for e in load_feedback(path)] == ["style-001", "style-002", "tone-001"]
