"""Weekly NHL betting edge-tracking & strategy-refinement agent.

Big-picture role:
    Weekly orchestrator (`nhl-analyst`) triggered on Mondays by `weekly-nhl-analyst.yml`.
    Loads `bets.csv`, enriches recent games via `scraper.py`, computes deterministic snapshots via
    `analytics.py`, runs `StarterAgent` with `feedback.json` + `suggestions.json` context, renders
    Markdown + standalone HTML (via `rendering.py`, consumed by `nhl-wix-sync` in
    `packages/nhl-betting`), and optionally emails the weekly report via `emailer.py`.

Dependencies:
    - Internal: `my_agent.agent.StarterAgent`, `nhl_analyst.*` (analytics, emailer, feedback,
      rendering, scraper, suggestions, tools).
    - Downstream consumers: `my_agent.nhl_analyst.monthly` (shares pipeline helpers),
      `nhl_betting.wix_cms` (consumes generated `NHL_ANALYST_REPORT_*.html` via GitHub Actions).
"""

from __future__ import annotations

import json
import os
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from google import genai

from my_agent.agent import DEFAULT_MODEL, AgentConfig, StarterAgent
from my_agent.nhl_analyst.analytics import (
    AnalystBetRow,
    load_analyst_bet_rows,
    rolling_drift,
    simulate_allocated_round_robin,
    simulate_round_robin,
    slice_by_division,
    slice_by_thresholds,
    summarize_context_patterns,
    summarize_overall,
)
from my_agent.nhl_analyst.emailer import send_analyst_email
from my_agent.nhl_analyst.feedback import (
    FEEDBACK_FILENAME,
    FeedbackEntry,
    load_feedback,
    render_feedback_addendum,
)
from my_agent.nhl_analyst.rendering import (
    build_report_html,
    render_deterministic_appendix,
    render_markdown_html,
)
from my_agent.nhl_analyst.scraper import MatchupContext, enrich_matchup_contexts
from my_agent.nhl_analyst.suggestions import (
    SUGGESTIONS_FILENAME,
    extract_suggestions,
    record_suggestions,
    render_suggestions_context,
)
from my_agent.nhl_analyst.tools import ANALYST_TOOL_DECLARATIONS, build_analyst_tools

__all__ = [
    "NHLAnalystResult",
    "NHL_ANALYST_SYSTEM_INSTRUCTION",
    "WORKFLOW_TIMEZONE",
    "build_analyst_agent",
    "compute_snapshot",
    "load_and_enrich_rows",
    "persist_and_publish_report",
    "render_deterministic_appendix",
    "render_markdown_html",
    "run_llm_synthesis",
    "run_weekly_analysis",
]

WORKFLOW_TIMEZONE = ZoneInfo("America/New_York")

NHL_ANALYST_SYSTEM_INSTRUCTION = """You are an NHL betting edge analyst reviewing a recency system.

Core thesis:
- Traditional models map stats to outcomes well historically, yet fail to predict next-game stats.
- This workflow leans into realized outcome clustering across 30 games (10 Home, 10 Away, 10 H2H):
  * Ties: tot_ties >= 8 (Round-Robin 2-3-N leg combos), >= 11 (combo + straight).
  * Overs: tot_overs >= 18.
- Multi-leg Round-Robin ties use asymmetric payouts so one hit night covers many losing slates.

Rules for your analysis:
1. Always call your deterministic tools before citing any count, hit rate, ROI, or game detail.
2. Call get_overall_summary, get_threshold_and_recency_slices, get_division_breakdown,
   simulate_round_robin_legs, simulate_allocated_round_robin, get_rolling_drift,
   and get_matchup_context_summary.
3. Test at least 2 concrete Challenger rules using run_challenger_rule (e.g., weighting H+A recency
   higher than multi-season H2H, tightening tot_ties to 9+, or filtering by division).
4. Use inspect_game_context on notable recent games if enriched data is available to check for
   roster/injury/goalie/special-teams explanations behind wins or losses.
   Bankroll sizing must use simulate_allocated_round_robin (standing split: 0.65u 2-leg, 0.25u
   3-leg, 0.10u N-leg where N = tie games on the slate); report staked/net units per tier
   and challenge the split with at least one alternative allocation.
5. Be disciplined about sample size: explicitly call out when settled counts are too small (n < 50)
   to promote a threshold change into production yet.
6. Output crisp Markdown sections:
   - Executive Edge Summary
   - Recency vs. Multi-Season H2H & Threshold Slicing
   - Round-Robin (2/3/4-Leg) & Bankroll Sizing Review
   - Roster, Goalie, Injury & Matchup Context Observations
   - Challenger Rule Experiments & Next-Week Recommendations
"""


@dataclass(frozen=True, slots=True)
class NHLAnalystResult:
    """Outputs produced by a weekly NHL analyst run."""

    date_iso: str
    report_path: Path
    report_html_path: Path
    snapshot_path: Path
    rows_analyzed: int
    contexts_enriched: int
    used_llm: bool
    email_sent: bool
    report_markdown: str


def build_analyst_agent(
    rows: Sequence[AnalystBetRow],
    contexts_by_url: dict[str, MatchupContext],
    *,
    model: str | None = None,
    client: genai.Client | None = None,
    max_tool_rounds: int = 12,
    feedback: Sequence[FeedbackEntry] = (),
    system_instruction: str = NHL_ANALYST_SYSTEM_INSTRUCTION,
    request_timeout_ms: int = 30_000,
    retry_budget_s: float = 30.0,
) -> StarterAgent:
    """Create a StarterAgent configured with NHL betting analysis tools."""
    config = AgentConfig(
        model=model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL),
        system_instruction=system_instruction + render_feedback_addendum(list(feedback)),
        tool_declarations=ANALYST_TOOL_DECLARATIONS,
        available_tools=build_analyst_tools(rows, contexts_by_url),
        max_tool_rounds=max_tool_rounds,
        request_timeout_ms=request_timeout_ms,
        retry_budget_s=retry_budget_s,
    )
    return StarterAgent(config=config, client=client)


def compute_snapshot(
    rows: Sequence[AnalystBetRow],
    contexts_by_url: dict[str, MatchupContext],
    *,
    date_iso: str,
) -> dict[str, Any]:
    """Build the deterministic weekly telemetry snapshot."""
    return {
        "generated_for_date": date_iso,
        "overall": summarize_overall(rows),
        "thresholds": slice_by_thresholds(rows),
        "division": slice_by_division(rows),
        "round_robin": simulate_round_robin(rows, leg_sizes=(2, 3, 4)),
        "allocated_round_robin": simulate_allocated_round_robin(rows),
        "rolling_7d": rolling_drift(rows, window_days=7, anchor_date=date_iso),
        "context_summary": summarize_context_patterns(rows, contexts_by_url),
    }


def load_and_enrich_rows(
    *,
    bets_csv: Path,
    analyst_cache_dir: Path,
    betting_cache_dir: Path | None,
    allow_scrape: bool,
    max_network_fetches: int,
) -> tuple[list[AnalystBetRow], dict[str, MatchupContext]]:
    """Load `bets.csv` and ethically enrich newest matchup URLs once."""
    rows = load_analyst_bet_rows(bets_csv)
    ordered_entries = [(r.date, r.game_url) for r in reversed(rows) if r.game_url]
    contexts_by_url = enrich_matchup_contexts(
        ordered_entries,
        analyst_cache_dir,
        betting_cache_dir=betting_cache_dir,
        allow_network=allow_scrape,
        max_network_fetches=max_network_fetches,
    )
    return rows, contexts_by_url


def run_llm_synthesis(
    *,
    rows: Sequence[AnalystBetRow],
    contexts_by_url: dict[str, MatchupContext],
    output_dir: Path,
    target_date: str,
    use_llm: bool,
    source: str,
    prompt_body: str,
    max_suggestion_items: int,
    agent_factory: Callable[..., Any],
    log_prefix: str,
) -> tuple[str, bool]:
    """Execute LLM synthesis with feedback/suggestions context, degrading gracefully on errors."""
    if not rows:
        return "_No rows found in `bets.csv`; skipping LLM analysis._", False
    if not use_llm:
        return "_LLM synthesis skipped (`--no-llm` mode)._", False

    agent = agent_factory(
        rows,
        contexts_by_url,
        feedback=load_feedback(output_dir / FEEDBACK_FILENAME),
    )
    full_prompt = prompt_body + render_suggestions_context(
        output_dir / SUGGESTIONS_FILENAME,
        source=source,
        max_items=max_suggestion_items,
    )
    try:
        narrative, raw_suggestions = extract_suggestions(agent.ask(full_prompt).strip())
        record_suggestions(
            output_dir / SUGGESTIONS_FILENAME,
            raw_suggestions,
            source=source,
            date_iso=target_date,
            rows=rows,
        )
        return narrative, True
    except Exception as exc:
        print(
            f"[{log_prefix}] LLM synthesis unavailable; using deterministic report: {exc}",
            flush=True,
        )
        traceback.print_exc()
        return (
            "_LLM synthesis unavailable; the deterministic appendix below was generated "
            "from the saved worksheet._",
            False,
        )


def persist_and_publish_report(
    *,
    output_dir: Path,
    file_prefix: str,
    target_date: str,
    report_title: str,
    agent_analysis: str,
    appendix: str,
    snapshot: Mapping[str, Any],
    send_email: bool,
    email_subject_prefix: str,
) -> tuple[Path, Path, Path, str, bool]:
    """Write Markdown, HTML, and JSON snapshot artifacts, and optionally email the report."""
    report_markdown = f"# {report_title} ({target_date})\n\n{agent_analysis}\n\n{appendix}"

    output_dir.mkdir(parents=True, exist_ok=True)
    date_slug = target_date.replace("-", "_")
    report_path = output_dir / f"{file_prefix}_REPORT_{date_slug}.md"
    report_html_path = output_dir / f"{file_prefix}_REPORT_{date_slug}.html"
    snapshot_path = output_dir / f"{file_prefix}_SNAPSHOT_{date_slug}.json"

    report_html = build_report_html(report_markdown, target_date, title_prefix=report_title)
    report_path.write_text(report_markdown, encoding="utf-8")
    report_html_path.write_text(report_html, encoding="utf-8")
    snapshot_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")

    email_sent = False
    if send_email:
        send_analyst_email(target_date, report_markdown, subject_prefix=email_subject_prefix)
        email_sent = True

    return report_path, report_html_path, snapshot_path, report_markdown, email_sent


def run_weekly_analysis(
    *,
    bets_csv: Path,
    output_dir: Path,
    analyst_cache_dir: Path,
    betting_cache_dir: Path | None = None,
    date_iso: str | None = None,
    allow_scrape: bool = True,
    max_network_fetches: int = 25,
    use_llm: bool = True,
    send_email: bool = False,
    client: genai.Client | None = None,
) -> NHLAnalystResult:
    """Run the weekly NHL edge analysis, persist report & snapshot, and optionally email."""
    target_date = date_iso or datetime.now(WORKFLOW_TIMEZONE).date().isoformat()
    rows, contexts_by_url = load_and_enrich_rows(
        bets_csv=bets_csv,
        analyst_cache_dir=analyst_cache_dir,
        betting_cache_dir=betting_cache_dir,
        allow_scrape=allow_scrape,
        max_network_fetches=max_network_fetches,
    )

    snapshot = compute_snapshot(rows, contexts_by_url, date_iso=target_date)
    appendix = render_deterministic_appendix(snapshot)
    prompt_body = (
        f"Run the weekly NHL betting edge audit for {target_date}. "
        f"There are {len(rows)} rows in bets.csv and {len(contexts_by_url)} enriched "
        "matchup contexts cached/scraped. Inspect the metrics, simulate Round-Robin leg "
        "structures, test Challenger thresholds, inspect notable game contexts, and "
        "summarize actionable refinements.\n"
    )
    agent_analysis, used_llm = run_llm_synthesis(
        rows=rows,
        contexts_by_url=contexts_by_url,
        output_dir=output_dir,
        target_date=target_date,
        use_llm=use_llm,
        source="weekly",
        prompt_body=prompt_body,
        max_suggestion_items=10,
        agent_factory=lambda r, ctx, feedback=(): build_analyst_agent(
            r, ctx, client=client, feedback=feedback
        ),
        log_prefix="nhl-analyst",
    )

    report_path, report_html_path, snapshot_path, report_markdown, email_sent = (
        persist_and_publish_report(
            output_dir=output_dir,
            file_prefix="NHL_ANALYST",
            target_date=target_date,
            report_title="NHL Weekly Edge & Refinement Report",
            agent_analysis=agent_analysis,
            appendix=appendix,
            snapshot=snapshot,
            send_email=send_email,
            email_subject_prefix="NHL Edge & Refinement Weekly Report",
        )
    )

    return NHLAnalystResult(
        date_iso=target_date,
        report_path=report_path,
        report_html_path=report_html_path,
        snapshot_path=snapshot_path,
        rows_analyzed=len(rows),
        contexts_enriched=len(contexts_by_url),
        used_llm=used_llm,
        email_sent=email_sent,
        report_markdown=report_markdown,
    )
