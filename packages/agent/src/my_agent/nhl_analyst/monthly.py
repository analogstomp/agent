"""Monthly NHL analyst: deeper bet-result analysis and audit of the weekly agent's reasoning."""

from __future__ import annotations

import json
import re
import traceback
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from google import genai

from my_agent.nhl_analyst.analyst import (
    NHL_ANALYST_SYSTEM_INSTRUCTION,
    WORKFLOW_TIMEZONE,
    _build_report_html,
    _send_analyst_email,
    build_analyst_agent,
    compute_snapshot,
    render_deterministic_appendix,
)
from my_agent.nhl_analyst.analytics import load_analyst_bet_rows, rolling_drift
from my_agent.nhl_analyst.feedback import FEEDBACK_FILENAME, load_feedback
from my_agent.nhl_analyst.scraper import enrich_matchup_contexts
from my_agent.nhl_analyst.suggestions import (
    SUGGESTIONS_FILENAME,
    extract_suggestions,
    record_suggestions,
    render_suggestions_context,
)

MONTHLY_WINDOW_DAYS = 30
WEEKLY_LOOKBACK_DAYS = 35
MAX_WEEKLY_REPORT_CHARS = 12_000
WEEKLY_REPORT_PATTERN = re.compile(r"^NHL_ANALYST_REPORT_(\d{4})_(\d{2})_(\d{2})\.md$")

NHL_MONTHLY_SYSTEM_INSTRUCTION = (
    NHL_ANALYST_SYSTEM_INSTRUCTION
    + """

MONTHLY ROLE (overrides the weekly output sections and next-week framing above):
- Daily runs are purely deterministic threshold rules. The weekly agent is LLM analysis that
  challenges and surfaces insights, proposing model changes only when strong.
- You are the monthly analyst. Your objective is to STEER the weekly agent by drawing reasonably
  concrete conclusions and recommendations from a deeper look at the last ~30 days (and the full
  history for comparison). Use more tool calls and depth than the weekly run.

Additional rules:
1. Audit the weekly reports supplied in the prompt. For each material weekly claim or
   recommendation, verify it with your own tool calls and label it Supported, Unsupported,
   Overstated, or Untestable. Flag claims made on n < 50 settled samples, cherry-picked windows,
   or conclusions that ignore variance, and note any recurring blind spots.
2. Look for stronger mathematical or qualitative correlations than the weekly run attempts:
   multiple threshold combinations, division/team/context splits, recency-window comparisons,
   and run_challenger_rule experiments (at least 5). Report effect sizes with sample sizes and
   state whether the evidence could plausibly be noise (e.g., compare to the breakeven rate).
3. Convert findings into concrete steering guidance for the weekly agent: what to keep, what to
   stop emphasizing, which specific rules/slices to test next, and any model/threshold changes
   (promote one only if the evidence is strong and n >= 50; otherwise list it as a watch item).
4. Output crisp Markdown sections:
   - Monthly Executive Summary
   - Month-over-History Performance & Drift
   - Weekly Agent Audit (claim-by-claim verdicts)
   - Deeper Correlation & Challenger Findings
   - Round-Robin & Bankroll Allocation Deep Dive
   - Alternative Betting Models (1-3 developed and backtested; see the suggestion box)
   - Steering Recommendations for the Weekly Agent (Keep / Stop / Test Next / Model Changes)
5. Develop alternative betting models: propose distinct rule sets or allocation schemes that
   could replace or run alongside the champion, justify each hypothesis, and backtest it with
   run_challenger_rule. Submit each through the suggestion box as kind alt_model.
"""
)


@dataclass(frozen=True, slots=True)
class NHLMonthlyResult:
    """Outputs produced by a monthly NHL analyst run."""

    date_iso: str
    report_path: Path
    report_html_path: Path
    snapshot_path: Path
    rows_analyzed: int
    contexts_enriched: int
    weekly_reports_audited: int
    used_llm: bool
    email_sent: bool
    report_markdown: str


def load_recent_weekly_reports(
    output_dir: Path,
    *,
    anchor_date: str,
    lookback_days: int = WEEKLY_LOOKBACK_DAYS,
) -> list[tuple[str, str]]:
    """Return (date_iso, markdown) for weekly reports within the lookback window, oldest first."""
    anchor = date.fromisoformat(anchor_date)
    earliest = anchor - timedelta(days=lookback_days)
    reports: list[tuple[str, str]] = []
    if not output_dir.is_dir():
        return reports
    for path in sorted(output_dir.glob("NHL_ANALYST_REPORT_*.md")):
        match = WEEKLY_REPORT_PATTERN.match(path.name)
        if not match:
            continue
        try:
            report_date = date(*(int(part) for part in match.groups()))
        except ValueError:
            continue
        if earliest <= report_date <= anchor:
            text = path.read_text(encoding="utf-8")
            reports.append((report_date.isoformat(), text))
    return reports


def _weekly_reports_for_prompt(reports: Sequence[tuple[str, str]]) -> str:
    """Include each weekly narrative but drop the deterministic appendix (tools recompute it)."""
    blocks: list[str] = []
    for report_date, text in reports:
        narrative = text.split("## Deterministic Telemetry Appendix", 1)[0].strip()
        if len(narrative) > MAX_WEEKLY_REPORT_CHARS:
            narrative = narrative[:MAX_WEEKLY_REPORT_CHARS] + "\n[...truncated...]"
        blocks.append(f"### Weekly report dated {report_date}\n\n{narrative}")
    return "\n\n".join(blocks)


def compute_monthly_snapshot(
    rows: Sequence[Any],
    contexts_by_url: dict[str, Any],
    *,
    date_iso: str,
) -> dict[str, Any]:
    """Weekly deterministic snapshot plus a 30-day drift window."""
    snapshot = compute_snapshot(rows, contexts_by_url, date_iso=date_iso)
    snapshot["rolling_30d"] = rolling_drift(
        rows, window_days=MONTHLY_WINDOW_DAYS, anchor_date=date_iso
    )
    return snapshot


def run_monthly_analysis(
    *,
    bets_csv: Path,
    output_dir: Path,
    analyst_cache_dir: Path,
    betting_cache_dir: Path | None = None,
    date_iso: str | None = None,
    allow_scrape: bool = True,
    max_network_fetches: int = 50,
    use_llm: bool = True,
    send_email: bool = False,
    client: genai.Client | None = None,
) -> NHLMonthlyResult:
    """Run the monthly analysis, persist report & snapshot, and optionally email."""
    target_date = date_iso or datetime.now(WORKFLOW_TIMEZONE).date().isoformat()
    rows = load_analyst_bet_rows(bets_csv)

    ordered_entries = [(r.date, r.game_url) for r in reversed(rows) if r.game_url]
    contexts_by_url = enrich_matchup_contexts(
        ordered_entries,
        analyst_cache_dir,
        betting_cache_dir=betting_cache_dir,
        allow_network=allow_scrape,
        max_network_fetches=max_network_fetches,
    )

    snapshot = compute_monthly_snapshot(rows, contexts_by_url, date_iso=target_date)
    appendix = render_deterministic_appendix(snapshot)
    weekly_reports = load_recent_weekly_reports(output_dir, anchor_date=target_date)

    agent_analysis = ""
    used_llm = False
    if use_llm and rows:
        agent = build_analyst_agent(
            rows,
            contexts_by_url,
            client=client,
            feedback=load_feedback(output_dir / FEEDBACK_FILENAME),
            system_instruction=NHL_MONTHLY_SYSTEM_INSTRUCTION,
            max_tool_rounds=30,
            request_timeout_ms=120_000,
            retry_budget_s=180.0,
        )
        weekly_block = (
            _weekly_reports_for_prompt(weekly_reports)
            if weekly_reports
            else "_No weekly reports were found for this window; skip the audit section._"
        )
        prompt = (
            f"Run the monthly NHL betting deep-dive and weekly-agent audit for {target_date}. "
            f"There are {len(rows)} rows in bets.csv and {len(contexts_by_url)} enriched "
            f"matchup contexts. Focus on the last {MONTHLY_WINDOW_DAYS} days versus history. "
            "Use your tools extensively, audit the weekly reports below, and finish with "
            "concrete steering recommendations for the weekly agent.\n\n"
            f"## Weekly reports to audit ({len(weekly_reports)})\n\n{weekly_block}\n\n"
            + render_suggestions_context(
                output_dir / SUGGESTIONS_FILENAME, source="monthly", max_items=25
            )
        )
        try:
            agent_analysis, raw_suggestions = extract_suggestions(agent.ask(prompt).strip())
            record_suggestions(
                output_dir / SUGGESTIONS_FILENAME,
                raw_suggestions,
                source="monthly",
                date_iso=target_date,
                rows=rows,
            )
            used_llm = True
        except Exception as exc:
            print(
                f"[nhl-monthly-analyst] LLM synthesis unavailable; using deterministic report: {exc}",
                flush=True,
            )
            traceback.print_exc()
            agent_analysis = (
                "_LLM synthesis unavailable; the deterministic appendix below was generated "
                "from the saved worksheet._"
            )
    elif not rows:
        agent_analysis = "_No rows found in `bets.csv`; skipping LLM analysis._"
    else:
        agent_analysis = "_LLM synthesis skipped (`--no-llm` mode)._"

    report_markdown = (
        f"# NHL Monthly Analysis & Weekly Audit Report ({target_date})\n\n"
        f"{agent_analysis}\n\n{appendix}"
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    date_slug = target_date.replace("-", "_")
    report_path = output_dir / f"NHL_MONTHLY_REPORT_{date_slug}.md"
    report_html_path = output_dir / f"NHL_MONTHLY_REPORT_{date_slug}.html"
    snapshot_path = output_dir / f"NHL_MONTHLY_SNAPSHOT_{date_slug}.json"

    report_html = _build_report_html(
        report_markdown, target_date, title_prefix="NHL Monthly Analysis & Weekly Audit Report"
    )
    report_path.write_text(report_markdown, encoding="utf-8")
    report_html_path.write_text(report_html, encoding="utf-8")
    snapshot_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")

    email_sent = False
    if send_email:
        _send_analyst_email(
            target_date, report_markdown, subject_prefix="NHL Monthly Analysis & Weekly Audit"
        )
        email_sent = True

    return NHLMonthlyResult(
        date_iso=target_date,
        report_path=report_path,
        report_html_path=report_html_path,
        snapshot_path=snapshot_path,
        rows_analyzed=len(rows),
        contexts_enriched=len(contexts_by_url),
        weekly_reports_audited=len(weekly_reports),
        used_llm=used_llm,
        email_sent=email_sent,
        report_markdown=report_markdown,
    )
