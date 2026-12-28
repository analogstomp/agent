"""Deterministic betting telemetry, slicing, Round-Robin simulation, and challenger backtests.

Big-picture role:
    Pure-Python analytics engine powering both deterministic report appendices and LLM
    function calls. Reads `packages/nhl-betting/data/bets.csv` directly and computes all
    hit rates, ROI estimates, Round-Robin simulations, and Challenger rule evaluations so
    the Gemini agent never performs mental arithmetic.

Dependencies:
    - Internal: `my_agent.nhl_analyst.scraper.MatchupContext`.
    - Callers: `nhl_analyst.tools`, `nhl_analyst.analyst`, `nhl_analyst.monthly`,
      and `nhl_analyst.suggestions` (`run_challenger_backtest`).
    - Data contract: Reads `packages/nhl-betting/data/bets.csv` independently of `nhl_betting`.
"""

from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from my_agent.nhl_analyst.scraper import MatchupContext

DEFAULT_TIE_DECIMAL_ODDS = 4.0  # +300 baseline regulation tie payout
DEFAULT_OVER_DECIMAL_ODDS = 1.9091  # -110 baseline O/U payout

# REFACTOR(data-duplication): `TEAM_META` duplicates `nhl_betting.constants.TEAMS` division/
# conference mappings so `packages/agent` stays import-independent. Consider sharing a
# static `teams.json` schema or workspace-common constant if a shared package is introduced.
TEAM_META: dict[str, tuple[str, str]] = {
    # Atlantic / East
    "BOS": ("atlantic", "east"),
    "BUF": ("atlantic", "east"),
    "DET": ("atlantic", "east"),
    "FLA": ("atlantic", "east"),
    "MON": ("atlantic", "east"),
    "OTT": ("atlantic", "east"),
    "TB": ("atlantic", "east"),
    "TOR": ("atlantic", "east"),
    # Metropolitan / East
    "CAR": ("metropolitan", "east"),
    "CLB": ("metropolitan", "east"),
    "NJ": ("metropolitan", "east"),
    "NYI": ("metropolitan", "east"),
    "NYR": ("metropolitan", "east"),
    "PHI": ("metropolitan", "east"),
    "PIT": ("metropolitan", "east"),
    "WAS": ("metropolitan", "east"),
    # Central / West
    "CHI": ("central", "west"),
    "COL": ("central", "west"),
    "DAL": ("central", "west"),
    "MIN": ("central", "west"),
    "NAS": ("central", "west"),
    "STL": ("central", "west"),
    "UTAH": ("central", "west"),
    "WIN": ("central", "west"),
    # Pacific / West
    "ANA": ("pacific", "west"),
    "CAL": ("pacific", "west"),
    "EDM": ("pacific", "west"),
    "LA": ("pacific", "west"),
    "SEA": ("pacific", "west"),
    "SJ": ("pacific", "west"),
    "VAN": ("pacific", "west"),
    "VEG": ("pacific", "west"),
}


@dataclass(frozen=True, slots=True)
class AnalystBetRow:
    """Single historical bet row read from bets.csv."""

    date: str
    home_team: str
    away_team: str
    home_last_ten: int
    away_last_ten: int
    h2h_last_ten: int
    bet_type: str
    win_loss: str
    bet_tier: str
    game_url: str
    result_detail: str
    line: str = ""

    @property
    def total_count(self) -> int:
        return self.home_last_ten + self.away_last_ten + self.h2h_last_ten

    @property
    def recent_team_count(self) -> int:
        """Sum of Home last-10 and Away last-10 (excluding multi-season H2H)."""
        return self.home_last_ten + self.away_last_ten

    @property
    def division_category(self) -> str:
        home_meta = TEAM_META.get(self.home_team)
        away_meta = TEAM_META.get(self.away_team)
        if not home_meta or not away_meta:
            return "unknown"
        if home_meta[0] == away_meta[0]:
            return "division"
        if home_meta[1] == away_meta[1]:
            return "conference"
        return "inter_conference"


def load_analyst_bet_rows(csv_path: Path) -> list[AnalystBetRow]:
    """Load bet rows from bets.csv without modifying or importing nhl_betting."""
    if not csv_path.is_file():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows: list[AnalystBetRow] = []
        for raw in reader:
            rows.append(
                AnalystBetRow(
                    date=raw["date"],
                    home_team=raw["home_team"],
                    away_team=raw["away_team"],
                    home_last_ten=int(raw["home_last_ten"]),
                    away_last_ten=int(raw["away_last_ten"]),
                    h2h_last_ten=int(raw["h2h_last_ten"]),
                    bet_type=raw["bet_type"].strip().lower(),
                    win_loss=(raw.get("win_loss") or "PENDING").strip().upper(),
                    bet_tier=(raw.get("bet_tier") or "").strip().lower(),
                    game_url=(raw.get("game_url") or "").strip(),
                    result_detail=(raw.get("result_detail") or "").strip(),
                    line=(raw.get("line") or "").strip(),
                )
            )
        return rows


def _decimal_odds_for_type(
    bet_type: str,
    *,
    tie_decimal: float = DEFAULT_TIE_DECIMAL_ODDS,
    over_decimal: float = DEFAULT_OVER_DECIMAL_ODDS,
) -> float:
    return tie_decimal if bet_type == "tie" else over_decimal


def _compute_bucket_stats(
    rows: Sequence[AnalystBetRow],
    *,
    decimal_odds: float,
) -> dict[str, Any]:
    wins = sum(1 for r in rows if r.win_loss == "WIN")
    losses = sum(1 for r in rows if r.win_loss == "LOSS")
    pushes = sum(1 for r in rows if r.win_loss == "PUSH")
    pending = sum(1 for r in rows if r.win_loss == "PENDING")
    decided = wins + losses
    risked = wins + losses + pushes

    hit_rate = round(wins / decided, 4) if decided else None
    breakeven = round(1.0 / decimal_odds, 4)
    net_units = round(wins * (decimal_odds - 1.0) - losses, 2)
    roi_pct = round((net_units / risked) * 100.0, 2) if risked else None

    return {
        "total": len(rows),
        "wins": wins,
        "losses": losses,
        "pushes": pushes,
        "pending": pending,
        "decided": decided,
        "hit_rate": hit_rate,
        "assumed_decimal_odds": round(decimal_odds, 4),
        "breakeven_hit_rate": breakeven,
        "edge_vs_breakeven": (round(hit_rate - breakeven, 4) if hit_rate is not None else None),
        "estimated_net_units": net_units,
        "estimated_roi_pct": roi_pct,
    }


def summarize_overall(
    rows: Sequence[AnalystBetRow],
    *,
    tie_decimal: float = DEFAULT_TIE_DECIMAL_ODDS,
    over_decimal: float = DEFAULT_OVER_DECIMAL_ODDS,
) -> dict[str, Any]:
    """Compute overall and per-bet-type/tier performance metrics."""
    tie_rows = [r for r in rows if r.bet_type == "tie"]
    over_rows = [r for r in rows if r.bet_type == "over"]
    combo_only = [r for r in tie_rows if r.bet_tier == "combo"]
    combo_plus_single = [r for r in tie_rows if r.bet_tier == "combo+single"]

    dates = sorted({r.date for r in rows})
    return {
        "date_range": {"start": dates[0], "end": dates[-1]} if dates else None,
        "total_rows": len(rows),
        "tie": _compute_bucket_stats(tie_rows, decimal_odds=tie_decimal),
        "tie_tiers": {
            "combo": _compute_bucket_stats(combo_only, decimal_odds=tie_decimal),
            "combo+single": _compute_bucket_stats(combo_plus_single, decimal_odds=tie_decimal),
        },
        "over": _compute_bucket_stats(over_rows, decimal_odds=over_decimal),
    }


def slice_by_thresholds(
    rows: Sequence[AnalystBetRow],
    *,
    tie_decimal: float = DEFAULT_TIE_DECIMAL_ODDS,
    over_decimal: float = DEFAULT_OVER_DECIMAL_ODDS,
) -> dict[str, Any]:
    """Slice settled bets by total count buckets and recent (H+A) vs H2H split."""
    tie_buckets: dict[str, list[AnalystBetRow]] = defaultdict(list)
    over_buckets: dict[str, list[AnalystBetRow]] = defaultdict(list)
    recency_split: dict[str, dict[str, list[AnalystBetRow]]] = {
        "tie": {"recent_heavy_ha_gte_6": [], "h2h_heavy_ha_lt_6": []},
        "over": {"recent_heavy_ha_gte_12": [], "h2h_heavy_ha_lt_12": []},
    }

    for row in rows:
        if row.bet_type == "tie":
            label = "11+" if row.total_count >= 11 else str(row.total_count)
            tie_buckets[label].append(row)
            key = "recent_heavy_ha_gte_6" if row.recent_team_count >= 6 else "h2h_heavy_ha_lt_6"
            recency_split["tie"][key].append(row)
        elif row.bet_type == "over":
            label = "20+" if row.total_count >= 20 else str(row.total_count)
            over_buckets[label].append(row)
            key = "recent_heavy_ha_gte_12" if row.recent_team_count >= 12 else "h2h_heavy_ha_lt_12"
            recency_split["over"][key].append(row)

    return {
        "tie_by_total_count": {
            k: _compute_bucket_stats(v, decimal_odds=tie_decimal)
            for k, v in sorted(tie_buckets.items())
        },
        "over_by_total_count": {
            k: _compute_bucket_stats(v, decimal_odds=over_decimal)
            for k, v in sorted(over_buckets.items())
        },
        "recency_vs_h2h_split": {
            "tie": {
                k: _compute_bucket_stats(v, decimal_odds=tie_decimal)
                for k, v in recency_split["tie"].items()
            },
            "over": {
                k: _compute_bucket_stats(v, decimal_odds=over_decimal)
                for k, v in recency_split["over"].items()
            },
        },
    }


def slice_by_division(
    rows: Sequence[AnalystBetRow],
    *,
    tie_decimal: float = DEFAULT_TIE_DECIMAL_ODDS,
    over_decimal: float = DEFAULT_OVER_DECIMAL_ODDS,
) -> dict[str, Any]:
    """Compare performance across division, conference, and inter-conference games."""
    grouped: dict[str, dict[str, list[AnalystBetRow]]] = {
        "tie": defaultdict(list),
        "over": defaultdict(list),
    }
    for row in rows:
        if row.bet_type in grouped:
            grouped[row.bet_type][row.division_category].append(row)

    return {
        "tie": {
            cat: _compute_bucket_stats(items, decimal_odds=tie_decimal)
            for cat, items in sorted(grouped["tie"].items())
        },
        "over": {
            cat: _compute_bucket_stats(items, decimal_odds=over_decimal)
            for cat, items in sorted(grouped["over"].items())
        },
    }


def _settled_ties_by_date(rows: Sequence[AnalystBetRow]) -> dict[str, list[AnalystBetRow]]:
    by_date: dict[str, list[AnalystBetRow]] = defaultdict(list)
    for row in rows:
        if row.bet_type == "tie" and row.win_loss in {"WIN", "LOSS"}:
            by_date[row.date].append(row)
    return by_date


def simulate_round_robin(
    rows: Sequence[AnalystBetRow],
    *,
    leg_sizes: Sequence[int] = (2, 3),
    tie_decimal: float = DEFAULT_TIE_DECIMAL_ODDS,
    stake_per_combo: float = 1.0,
) -> dict[str, Any]:
    """Replay daily Round-Robin tie parlays across settled slates."""
    by_date = _settled_ties_by_date(rows)

    per_leg: dict[str, dict[str, Any]] = {}
    overall_staked = 0.0
    overall_return = 0.0

    for leg_k in sorted({k for k in leg_sizes if k >= 2}):
        slates_played = 0
        winning_slates = 0
        total_combos = 0
        winning_combos = 0
        staked = 0.0
        returned = 0.0
        current_loss_streak = 0
        max_loss_streak = 0
        best_slate: dict[str, Any] | None = None

        for date_iso in sorted(by_date):
            day_rows = by_date[date_iso]
            n_games = len(day_rows)
            if n_games < leg_k:
                continue
            n_wins = sum(1 for r in day_rows if r.win_loss == "WIN")
            combos = math.comb(n_games, leg_k)
            hit_combos = math.comb(n_wins, leg_k)
            day_stake = combos * stake_per_combo
            day_return = hit_combos * stake_per_combo * (tie_decimal**leg_k)
            day_net = day_return - day_stake

            slates_played += 1
            total_combos += combos
            winning_combos += hit_combos
            staked += day_stake
            returned += day_return

            if hit_combos > 0:
                winning_slates += 1
                current_loss_streak = 0
            else:
                current_loss_streak += 1
                max_loss_streak = max(max_loss_streak, current_loss_streak)

            if best_slate is None or day_net > best_slate["net_units"]:
                best_slate = {
                    "date": date_iso,
                    "games": n_games,
                    "wins": n_wins,
                    "winning_combos": hit_combos,
                    "net_units": round(day_net, 2),
                }

        net_profit = round(returned - staked, 2)
        roi_pct = round((net_profit / staked) * 100.0, 2) if staked > 0 else None
        per_leg[f"{leg_k}_leg"] = {
            "leg_size": leg_k,
            "slates_played": slates_played,
            "winning_slates": winning_slates,
            "total_combos": total_combos,
            "winning_combos": winning_combos,
            "total_staked_units": round(staked, 2),
            "total_return_units": round(returned, 2),
            "net_profit_units": net_profit,
            "roi_pct": roi_pct,
            "max_losing_streak_slates": max_loss_streak,
            "best_slate": best_slate,
        }
        overall_staked += staked
        overall_return += returned

    overall_net = round(overall_return - overall_staked, 2)
    return {
        "assumed_single_tie_decimal_odds": tie_decimal,
        "stake_per_combo_units": stake_per_combo,
        "by_leg_size": per_leg,
        "combined": {
            "total_staked_units": round(overall_staked, 2),
            "total_return_units": round(overall_return, 2),
            "net_profit_units": overall_net,
            "roi_pct": round((overall_net / overall_staked) * 100.0, 2)
            if overall_staked > 0
            else None,
        },
    }


DEFAULT_TIER_ALLOCATION: dict[str, float] = {"2": 0.65, "3": 0.25, "N": 0.10}


def normalize_allocation(allocation: Mapping[str, Any] | None) -> dict[str, float]:
    """Coerce LLM-supplied tier keys ("2", '"2"', "2-leg", "n_leg") to "2"/"3"/.../"N"."""
    if not allocation:
        return dict(DEFAULT_TIER_ALLOCATION)
    normalized: dict[str, float] = {}
    for raw_key, budget in allocation.items():
        token = re.sub(r"(?i)[\s\"'_-]*legs?$", "", str(raw_key)).strip(" \"'")
        key = "N" if token.upper() == "N" else token
        if key != "N" and not (key.isdigit() and int(key) >= 2):
            raise ValueError(f"Invalid allocation tier {raw_key!r}; use 2, 3, 4... or N")
        normalized[key] = float(budget)
    return normalized


def simulate_allocated_round_robin(
    rows: Sequence[AnalystBetRow],
    *,
    allocation: Mapping[str, float] | None = None,
    tie_decimal: float = DEFAULT_TIE_DECIMAL_ODDS,
) -> dict[str, Any]:
    """Replay daily tie parlays with a fixed per-slate unit budget per leg tier.

    Each tier's budget is split evenly across its combinations. Tier "N" is the single
    parlay of every tie game on the slate and is only played when N > 3 (otherwise it
    duplicates the 2/3-leg tiers). Tiers that cannot be built on a slate stay unstaked.
    """
    alloc = normalize_allocation(allocation)
    by_date = _settled_ties_by_date(rows)

    tiers: dict[str, dict[str, Any]] = {
        key: {
            "budget_per_slate": budget,
            "slates_played": 0,
            "winning_slates": 0,
            "staked": 0.0,
            "returned": 0.0,
        }
        for key, budget in alloc.items()
    }
    daily_net: list[dict[str, Any]] = []

    for date_iso in sorted(by_date):
        day_rows = by_date[date_iso]
        n_games = len(day_rows)
        n_wins = sum(1 for r in day_rows if r.win_loss == "WIN")
        day_staked = day_return = 0.0
        for key, tier in tiers.items():
            if key.upper() == "N":
                leg_k = n_games if n_games > 3 else 0
            else:
                leg_k = int(key)
            if leg_k < 2 or n_games < leg_k:
                continue
            combos = math.comb(n_games, leg_k)
            hits = math.comb(n_wins, leg_k)
            stake_each = tier["budget_per_slate"] / combos
            returned = hits * stake_each * (tie_decimal**leg_k)
            tier["slates_played"] += 1
            tier["winning_slates"] += 1 if hits else 0
            tier["staked"] += tier["budget_per_slate"]
            tier["returned"] += returned
            day_staked += tier["budget_per_slate"]
            day_return += returned
        if day_staked:
            daily_net.append({"date": date_iso, "net_units": round(day_return - day_staked, 3)})

    total_staked = total_return = 0.0
    out_tiers: dict[str, dict[str, Any]] = {}
    for key, tier in tiers.items():
        net = tier["returned"] - tier["staked"]
        total_staked += tier["staked"]
        total_return += tier["returned"]
        out_tiers[f"{key}_leg"] = {
            "budget_per_slate_units": tier["budget_per_slate"],
            "slates_played": tier["slates_played"],
            "winning_slates": tier["winning_slates"],
            "total_staked_units": round(tier["staked"], 3),
            "total_return_units": round(tier["returned"], 3),
            "net_profit_units": round(net, 3),
            "roi_pct": round(net / tier["staked"] * 100.0, 2) if tier["staked"] else None,
        }
    net_total = total_return - total_staked
    return {
        "assumed_single_tie_decimal_odds": tie_decimal,
        "allocation_units_per_slate": {f"{k}_leg": v for k, v in alloc.items()},
        "by_tier": out_tiers,
        "combined": {
            "total_staked_units": round(total_staked, 3),
            "total_return_units": round(total_return, 3),
            "net_profit_units": round(net_total, 3),
            "roi_pct": round(net_total / total_staked * 100.0, 2) if total_staked else None,
        },
        "daily_net": daily_net,
    }


def rolling_drift(
    rows: Sequence[AnalystBetRow],
    *,
    window_days: int = 7,
    anchor_date: str | None = None,
    tie_decimal: float = DEFAULT_TIE_DECIMAL_ODDS,
    over_decimal: float = DEFAULT_OVER_DECIMAL_ODDS,
) -> dict[str, Any]:
    """Compare the latest window_days against earlier settled bets."""
    settled_dates = sorted({r.date for r in rows if r.win_loss in {"WIN", "LOSS", "PUSH"}})
    if not settled_dates:
        return {"window_days": window_days, "recent": None, "prior": None}

    end_iso = anchor_date or settled_dates[-1]
    cutoff_iso = (
        datetime.fromisoformat(end_iso).date() - timedelta(days=max(window_days - 1, 0))
    ).isoformat()

    recent_rows = [r for r in rows if r.date >= cutoff_iso and r.date <= end_iso]
    prior_rows = [r for r in rows if r.date < cutoff_iso]

    return {
        "window_days": window_days,
        "window_start": cutoff_iso,
        "window_end": end_iso,
        "recent": summarize_overall(
            recent_rows, tie_decimal=tie_decimal, over_decimal=over_decimal
        ),
        "prior": summarize_overall(prior_rows, tie_decimal=tie_decimal, over_decimal=over_decimal)
        if prior_rows
        else None,
    }


def run_challenger_backtest(
    rows: Sequence[AnalystBetRow],
    *,
    min_tot_ties: int | None = None,
    min_recent_ties: int | None = None,
    min_tot_overs: int | None = None,
    min_recent_overs: int | None = None,
    division_only: bool = False,
    tie_decimal: float = DEFAULT_TIE_DECIMAL_ODDS,
    over_decimal: float = DEFAULT_OVER_DECIMAL_ODDS,
) -> dict[str, Any]:
    """Compare a candidate threshold/filter rule against the Champion baseline."""
    champion_tie = [r for r in rows if r.bet_type == "tie"]
    champion_over = [r for r in rows if r.bet_type == "over"]

    def _matches_tie(row: AnalystBetRow) -> bool:
        if min_tot_ties is not None and row.total_count < min_tot_ties:
            return False
        if min_recent_ties is not None and row.recent_team_count < min_recent_ties:
            return False
        if division_only and row.division_category != "division":
            return False
        return True

    def _matches_over(row: AnalystBetRow) -> bool:
        if min_tot_overs is not None and row.total_count < min_tot_overs:
            return False
        if min_recent_overs is not None and row.recent_team_count < min_recent_overs:
            return False
        if division_only and row.division_category != "division":
            return False
        return True

    challenger_tie = [r for r in champion_tie if _matches_tie(r)]
    challenger_over = [r for r in champion_over if _matches_over(r)]

    return {
        "filters": {
            "min_tot_ties": min_tot_ties,
            "min_recent_ties": min_recent_ties,
            "min_tot_overs": min_tot_overs,
            "min_recent_overs": min_recent_overs,
            "division_only": division_only,
        },
        "tie": {
            "champion": _compute_bucket_stats(champion_tie, decimal_odds=tie_decimal),
            "challenger": _compute_bucket_stats(challenger_tie, decimal_odds=tie_decimal),
            "champion_rr_2_3": simulate_round_robin(
                champion_tie, leg_sizes=(2, 3), tie_decimal=tie_decimal
            )["combined"],
            "challenger_rr_2_3": simulate_round_robin(
                challenger_tie, leg_sizes=(2, 3), tie_decimal=tie_decimal
            )["combined"],
        },
        "over": {
            "champion": _compute_bucket_stats(champion_over, decimal_odds=over_decimal),
            "challenger": _compute_bucket_stats(challenger_over, decimal_odds=over_decimal),
        },
    }


def summarize_context_patterns(
    rows: Sequence[AnalystBetRow],
    contexts_by_url: dict[str, MatchupContext],
) -> dict[str, Any]:
    """Summarize scraped roster/injury/goalie/odds telemetry across settled games."""
    enriched_games = 0
    win_injury_counts: list[int] = []
    loss_injury_counts: list[int] = []
    sample_games: list[dict[str, Any]] = []

    seen_keys: set[tuple[str, str, str]] = set()
    for row in rows:
        ctx = contexts_by_url.get(row.game_url)
        if ctx is None:
            continue
        if row.win_loss == "WIN":
            win_injury_counts.append(len(ctx.injuries))
        elif row.win_loss == "LOSS":
            loss_injury_counts.append(len(ctx.injuries))

        game_key = (row.date, row.away_team, row.home_team)
        if game_key in seen_keys:
            continue
        seen_keys.add(game_key)
        enriched_games += 1

        if len(sample_games) < 12:
            sample_games.append(
                {
                    "date": row.date,
                    "matchup": f"{row.away_team} @ {row.home_team}",
                    "bet_type": row.bet_type,
                    "win_loss": row.win_loss,
                    "injury_count": len(ctx.injuries),
                    "starter_count": len(ctx.starters),
                    "recent_goalies": [
                        f"{g.team_side}:{g.goalie}({g.sv_pct})" for g in ctx.recent_goalies[:4]
                    ],
                    "odds_snapshot": ctx.odds_snapshot,
                    "final_scores": ctx.final_scores,
                }
            )

    return {
        "enriched_unique_games": enriched_games,
        "avg_injuries_on_wins": (
            round(sum(win_injury_counts) / len(win_injury_counts), 2) if win_injury_counts else None
        ),
        "avg_injuries_on_losses": (
            round(sum(loss_injury_counts) / len(loss_injury_counts), 2)
            if loss_injury_counts
            else None
        ),
        "recent_enriched_games": sample_games,
    }
