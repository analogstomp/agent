"""Interactions API tool declarations and handlers for the NHL Analyst agent.

Big-picture role:
    Bridges `StarterAgent` (`my_agent.agent`) to deterministic Python analytics
    (`my_agent.nhl_analyst.analytics`) and enriched game context (`my_agent.nhl_analyst.scraper`).
    Every statistic or matchup detail cited in weekly/monthly reports comes from these tools.

Dependencies:
    - Internal: `my_agent.nhl_analyst.analytics`, `my_agent.nhl_analyst.scraper.MatchupContext`.
    - Callers: `my_agent.nhl_analyst.analyst.build_analyst_agent` (used by both weekly & monthly).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from my_agent.nhl_analyst.analytics import (
    DEFAULT_OVER_DECIMAL_ODDS,
    DEFAULT_TIE_DECIMAL_ODDS,
    AnalystBetRow,
    rolling_drift,
    run_challenger_backtest,
    simulate_allocated_round_robin,
    simulate_round_robin,
    slice_by_division,
    slice_by_thresholds,
    summarize_context_patterns,
    summarize_overall,
)
from my_agent.nhl_analyst.scraper import MatchupContext


@dataclass(frozen=True, slots=True)
class _ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    factory: Callable[[Sequence[AnalystBetRow], dict[str, MatchupContext]], Callable[..., Any]]

    def to_declaration(self) -> dict[str, Any]:
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


def _make_overall_summary(
    rows: Sequence[AnalystBetRow], _contexts: dict[str, MatchupContext]
) -> Callable[..., Any]:
    def get_overall_summary(
        tie_decimal_odds: float = DEFAULT_TIE_DECIMAL_ODDS,
        over_decimal_odds: float = DEFAULT_OVER_DECIMAL_ODDS,
    ) -> dict[str, Any]:
        return summarize_overall(rows, tie_decimal=tie_decimal_odds, over_decimal=over_decimal_odds)

    return get_overall_summary


def _make_threshold_slices(
    rows: Sequence[AnalystBetRow], _contexts: dict[str, MatchupContext]
) -> Callable[..., Any]:
    return lambda: slice_by_thresholds(rows)


def _make_division_breakdown(
    rows: Sequence[AnalystBetRow], _contexts: dict[str, MatchupContext]
) -> Callable[..., Any]:
    return lambda: slice_by_division(rows)


def _make_round_robin_legs(
    rows: Sequence[AnalystBetRow], _contexts: dict[str, MatchupContext]
) -> Callable[..., Any]:
    def simulate_round_robin_legs(
        leg_sizes: list[int] | None = None,
        tie_decimal_odds: float = DEFAULT_TIE_DECIMAL_ODDS,
        stake_per_combo: float = 1.0,
    ) -> dict[str, Any]:
        return simulate_round_robin(
            rows,
            leg_sizes=leg_sizes or [2, 3, 4],
            tie_decimal=tie_decimal_odds,
            stake_per_combo=stake_per_combo,
        )

    return simulate_round_robin_legs


def _make_allocated_round_robin(
    rows: Sequence[AnalystBetRow], _contexts: dict[str, MatchupContext]
) -> Callable[..., Any]:
    def simulate_allocated_round_robin_tool(
        two_leg_units: float = 0.65,
        three_leg_units: float = 0.25,
        n_leg_units: float = 0.10,
        four_leg_units: float = 0.0,
        tie_decimal_odds: float = DEFAULT_TIE_DECIMAL_ODDS,
    ) -> dict[str, Any]:
        allocation = {"2": two_leg_units, "3": three_leg_units, "N": n_leg_units}
        if four_leg_units:
            allocation["4"] = four_leg_units
        return simulate_allocated_round_robin(
            rows,
            allocation={k: float(v) for k, v in allocation.items()},
            tie_decimal=tie_decimal_odds,
        )

    return simulate_allocated_round_robin_tool


def _make_rolling_drift(
    rows: Sequence[AnalystBetRow], _contexts: dict[str, MatchupContext]
) -> Callable[..., Any]:
    def get_rolling_drift(window_days: int = 7) -> dict[str, Any]:
        return rolling_drift(rows, window_days=window_days)

    return get_rolling_drift


def _make_challenger_rule(
    rows: Sequence[AnalystBetRow], _contexts: dict[str, MatchupContext]
) -> Callable[..., Any]:
    def run_challenger_rule(
        min_tot_ties: int | None = None,
        min_recent_ties: int | None = None,
        min_tot_overs: int | None = None,
        min_recent_overs: int | None = None,
        division_only: bool = False,
    ) -> dict[str, Any]:
        return run_challenger_backtest(
            rows,
            min_tot_ties=min_tot_ties,
            min_recent_ties=min_recent_ties,
            min_tot_overs=min_tot_overs,
            min_recent_overs=min_recent_overs,
            division_only=division_only,
        )

    return run_challenger_rule


def _make_context_summary(
    rows: Sequence[AnalystBetRow], contexts_by_url: dict[str, MatchupContext]
) -> Callable[..., Any]:
    return lambda: summarize_context_patterns(rows, contexts_by_url)


def _make_inspect_game_context(
    rows: Sequence[AnalystBetRow], contexts_by_url: dict[str, MatchupContext]
) -> Callable[..., Any]:
    def inspect_game_context(date: str, team: str) -> dict[str, Any]:
        target_team = team.strip().upper()
        matched_rows = [
            r
            for r in rows
            if r.date == date.strip() and (r.home_team == target_team or r.away_team == target_team)
        ]
        if not matched_rows:
            return {"error": f"No bet rows found for {target_team} on {date}."}

        row = matched_rows[0]
        ctx = contexts_by_url.get(row.game_url)
        return {
            "bet_rows": [
                {
                    "bet_type": r.bet_type,
                    "bet_tier": r.bet_tier,
                    "win_loss": r.win_loss,
                    "home_last_ten": r.home_last_ten,
                    "away_last_ten": r.away_last_ten,
                    "h2h_last_ten": r.h2h_last_ten,
                    "result_detail": r.result_detail,
                }
                for r in matched_rows
            ],
            "context": ctx.to_dict() if ctx is not None else None,
        }

    return inspect_game_context


_TOOL_SPECS: tuple[_ToolSpec, ...] = (
    _ToolSpec(
        name="get_overall_summary",
        description=(
            "Return overall settled and pending bet counts, hit rates, breakeven thresholds, "
            "and estimated single-unit ROI for tie (combo / combo+single) and over bets."
        ),
        parameters={
            "type": "object",
            "properties": {
                "tie_decimal_odds": {
                    "type": "number",
                    "description": "Assumed single regulation-tie decimal odds (default 4.0).",
                },
                "over_decimal_odds": {
                    "type": "number",
                    "description": "Assumed single over decimal odds (default 1.9091).",
                },
            },
        },
        factory=_make_overall_summary,
    ),
    _ToolSpec(
        name="get_threshold_and_recency_slices",
        description=(
            "Slice settled bets by total qualifying count (e.g., 8, 9, 10, 11+ ties) and by "
            "recent team form (home + away) versus multi-season head-to-head share."
        ),
        parameters={"type": "object", "properties": {}},
        factory=_make_threshold_slices,
    ),
    _ToolSpec(
        name="get_division_breakdown",
        description=(
            "Compare tie and over hit rates and estimated ROI across division, conference, "
            "and inter-conference matchups."
        ),
        parameters={"type": "object", "properties": {}},
        factory=_make_division_breakdown,
    ),
    _ToolSpec(
        name="simulate_round_robin_legs",
        description=(
            "Simulate daily Round-Robin tie parlays across settled slates for specified leg sizes "
            "(e.g., [2, 3] or [2, 3, 4]) to inspect ROI, winning slates, and losing streaks."
        ),
        parameters={
            "type": "object",
            "properties": {
                "leg_sizes": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Parlay leg sizes >= 2 to simulate (default [2, 3, 4]).",
                },
                "tie_decimal_odds": {
                    "type": "number",
                    "description": "Single-leg regulation tie decimal odds (default 4.0).",
                },
                "stake_per_combo": {
                    "type": "number",
                    "description": "Unit stake per combination (default 1.0).",
                },
            },
        },
        factory=_make_round_robin_legs,
    ),
    _ToolSpec(
        name="simulate_allocated_round_robin",
        description=(
            "Replay daily tie parlays using the standing unit allocation per slate "
            "(default 0.65u 2-leg, 0.25u 3-leg, 0.10u N-leg where N = tie games that day, "
            "each budget split evenly across its combos). Use this for bankroll sizing; "
            "pass the *_units arguments to challenge the split."
        ),
        parameters={
            "type": "object",
            "properties": {
                "two_leg_units": {
                    "type": "number",
                    "description": "Units per slate for 2-leg parlays (default 0.65).",
                },
                "three_leg_units": {
                    "type": "number",
                    "description": "Units per slate for 3-leg parlays (default 0.25).",
                },
                "n_leg_units": {
                    "type": "number",
                    "description": (
                        "Units per slate for the all-tie-games N-leg parlay (default 0.10)."
                    ),
                },
                "four_leg_units": {
                    "type": "number",
                    "description": (
                        "Optional units per slate for 4-leg parlays (default 0, not played)."
                    ),
                },
                "tie_decimal_odds": {
                    "type": "number",
                    "description": "Single-leg regulation tie decimal odds (default 4.0).",
                },
            },
        },
        factory=_make_allocated_round_robin,
    ),
    _ToolSpec(
        name="get_rolling_drift",
        description=(
            "Compare the latest N-day settled window against earlier history to detect "
            "edge expansion, cold streaks, or regime drift."
        ),
        parameters={
            "type": "object",
            "properties": {
                "window_days": {
                    "type": "integer",
                    "description": "Number of days in the recent rolling window (default 7).",
                },
            },
        },
        factory=_make_rolling_drift,
    ),
    _ToolSpec(
        name="run_challenger_rule",
        description="Backtest a candidate threshold or filter rule against the Champion baseline.",
        parameters={
            "type": "object",
            "properties": {
                "min_tot_ties": {
                    "type": "integer",
                    "description": "Optional minimum total ties (H + A + H2H).",
                },
                "min_recent_ties": {
                    "type": "integer",
                    "description": "Optional minimum recent team ties (H + A only).",
                },
                "min_tot_overs": {
                    "type": "integer",
                    "description": "Optional minimum total overs (H + A + H2H).",
                },
                "min_recent_overs": {
                    "type": "integer",
                    "description": "Optional minimum recent team overs (H + A only).",
                },
                "division_only": {
                    "type": "boolean",
                    "description": "Restrict challenger to intra-division matchups.",
                },
            },
        },
        factory=_make_challenger_rule,
    ),
    _ToolSpec(
        name="get_matchup_context_summary",
        description=(
            "Summarize scraped pregame/postgame matchup context (injuries, starters, "
            "goaltender SV%, odds snapshots, and final scores) across enriched games."
        ),
        parameters={"type": "object", "properties": {}},
        factory=_make_context_summary,
    ),
    _ToolSpec(
        name="inspect_game_context",
        description=(
            "Retrieve detailed scraped rosters/starters, injuries, goaltender form, team stats, "
            "and odds/scores for a specific game by date (YYYY-MM-DD) and team abbreviation."
        ),
        parameters={
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "Game date in YYYY-MM-DD."},
                "team": {
                    "type": "string",
                    "description": "Home or away team code (e.g., COL, TOR, FLA).",
                },
            },
            "required": ["date", "team"],
        },
        factory=_make_inspect_game_context,
    ),
)

ANALYST_TOOL_DECLARATIONS: list[dict[str, Any]] = [spec.to_declaration() for spec in _TOOL_SPECS]


def build_analyst_tools(
    rows: Sequence[AnalystBetRow],
    contexts_by_url: dict[str, MatchupContext],
) -> dict[str, Callable[..., Any]]:
    """Bind deterministic analysis tools to a loaded bets.csv + matchup context dataset."""
    return {spec.name: spec.factory(rows, contexts_by_url) for spec in _TOOL_SPECS}
