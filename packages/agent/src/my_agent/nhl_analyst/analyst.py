"""Weekly NHL betting edge-tracking & strategy-refinement agent."""

from __future__ import annotations

import html
import json
import os
import re
import smtplib
import ssl
import traceback
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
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
from my_agent.nhl_analyst.feedback import (
    FEEDBACK_FILENAME,
    FeedbackEntry,
    load_feedback,
    render_feedback_addendum,
)
from my_agent.nhl_analyst.scraper import MatchupContext, enrich_matchup_contexts
from my_agent.nhl_analyst.suggestions import (
    SUGGESTIONS_FILENAME,
    extract_suggestions,
    record_suggestions,
    render_suggestions_context,
)
from my_agent.nhl_analyst.tools import ANALYST_TOOL_DECLARATIONS, build_analyst_tools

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
   simulate_round_robin_legs, simulate_allocated_round_robin, get_rolling_drift, and get_matchup_context_summary.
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


def _format_pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def render_deterministic_appendix(snapshot: Mapping[str, Any]) -> str:
    """Format deterministic summary tables from the weekly snapshot."""
    overall = snapshot["overall"]
    tie = overall["tie"]
    over = overall["over"]
    rr = snapshot["round_robin"]["by_leg_size"]

    lines = [
        "## Deterministic Telemetry Appendix",
        "",
        "### Overall Performance (Baseline +300 Tie / -110 Over)",
        "",
        "| Market | Decided (W-L-P) | Pending | Hit Rate | Breakeven | Est. Net Units | Est. ROI |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        (
            f"| Tie | {tie['decided']} ({tie['wins']}-{tie['losses']}-{tie['pushes']}) "
            f"| {tie['pending']} | {_format_pct(tie['hit_rate'])} "
            f"| {_format_pct(tie['breakeven_hit_rate'])} "
            f"| {tie['estimated_net_units']:+.2f}u "
            f"| {tie['estimated_roi_pct'] if tie['estimated_roi_pct'] is not None else 'n/a'}% |"
        ),
        (
            f"| Over | {over['decided']} ({over['wins']}-{over['losses']}-{over['pushes']}) "
            f"| {over['pending']} | {_format_pct(over['hit_rate'])} "
            f"| {_format_pct(over['breakeven_hit_rate'])} "
            f"| {over['estimated_net_units']:+.2f}u "
            f"| {over['estimated_roi_pct'] if over['estimated_roi_pct'] is not None else 'n/a'}% |"
        ),
        "",
        "### Round-Robin Tie Simulation (Settled Slates @ 4.0 Decimal / Leg)",
        "",
        "| Leg Size | Slates | Winning Slates | Combos Hit / Total "
        "| Net Units | ROI | Max Loss Streak |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for label, stats in rr.items():
        roi_str = f"{stats['roi_pct']}%" if stats["roi_pct"] is not None else "n/a"
        lines.append(
            f"| {label} | {stats['slates_played']} | {stats['winning_slates']} "
            f"| {stats['winning_combos']} / {stats['total_combos']} "
            f"| {stats['net_profit_units']:+.2f}u | {roi_str} "
            f"| {stats['max_losing_streak_slates']} slates |"
        )
    alloc = snapshot["allocated_round_robin"]
    lines += [
        "",
        "### Allocated Tie Parlays (0.65u 2-leg / 0.25u 3-leg / 0.10u N-leg per slate)",
        "",
        "| Tier | Budget/Slate | Slates | Winning Slates | Staked | Net Units | ROI |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for label, stats in alloc["by_tier"].items():
        roi_str = f"{stats['roi_pct']}%" if stats["roi_pct"] is not None else "n/a"
        lines.append(
            f"| {label.replace('_', '-')} | {stats['budget_per_slate_units']}u | {stats['slates_played']} "
            f"| {stats['winning_slates']} | {stats['total_staked_units']:.2f}u "
            f"| {stats['net_profit_units']:+.2f}u | {roi_str} |"
        )
    combined = alloc["combined"]
    roi_str = f"{combined['roi_pct']}%" if combined["roi_pct"] is not None else "n/a"
    lines.append(
        f"| **Combined** | | | | {combined['total_staked_units']:.2f}u "
        f"| {combined['net_profit_units']:+.2f}u | {roi_str} |"
    )
    lines.append("")
    return "\n".join(lines)


def _render_inline_markdown(text: str) -> str:
    token_pattern = re.compile(
        r"\[([^\]]+)\]\(([^)\s]+)\)|`([^`]+)`|\*\*(.+?)\*\*|__(.+?)__"
        r"|\*(?!\s)(.+?)(?<!\s)\*|_(?!\s)(.+?)(?<!\s)_"
    )
    parts: list[str] = []
    position = 0
    for match in token_pattern.finditer(text):
        parts.append(html.escape(text[position : match.start()]))
        label, url, code, bold, bold_alt, italic, italic_alt = match.groups()
        if url is not None:
            parsed_url = urlsplit(url)
            if parsed_url.scheme in {"http", "https"} and parsed_url.netloc:
                parts.append(
                    f'<a href="{html.escape(url, quote=True)}" rel="noopener noreferrer">'
                    f"{html.escape(label)}</a>"
                )
            else:
                parts.append(html.escape(label))
        elif code is not None:
            parts.append(f"<code>{html.escape(code)}</code>")
        elif bold is not None or bold_alt is not None:
            parts.append(f"<strong>{html.escape(bold or bold_alt or '')}</strong>")
        else:
            parts.append(f"<em>{html.escape(italic or italic_alt or '')}</em>")
        position = match.end()
    parts.append(html.escape(text[position:]))
    return "".join(parts)


def _table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_table_separator(line: str) -> bool:
    cells = _table_cells(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def render_markdown_html(markdown_text: str) -> str:
    """Render the report's Markdown subset as escaped, self-contained HTML."""
    lines = markdown_text.splitlines()
    blocks: list[str] = []
    index = 0

    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue

        if line.startswith("```"):
            index += 1
            code_lines: list[str] = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code_lines.append(lines[index])
                index += 1
            index += index < len(lines)
            blocks.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading:
            level = len(heading.group(1))
            blocks.append(f"<h{level}>{_render_inline_markdown(heading.group(2))}</h{level}>")
            index += 1
            continue

        if re.fullmatch(r"(?:-{3,}|_{3,}|\*{3,})", line):
            blocks.append("<hr>")
            index += 1
            continue

        if index + 1 < len(lines) and "|" in line and _is_table_separator(lines[index + 1]):
            headers = _table_cells(line)
            index += 2
            rows: list[list[str]] = []
            while index < len(lines) and lines[index].strip() and "|" in lines[index]:
                rows.append(_table_cells(lines[index]))
                index += 1
            header_html = "".join(
                f'<th scope="col">{_render_inline_markdown(cell)}</th>' for cell in headers
            )
            row_html = []
            for row in rows:
                cells = "".join(
                    f"<td>{_render_inline_markdown(cell)}</td>" for cell in row[: len(headers)]
                )
                cells += "<td></td>" * max(0, len(headers) - len(row))
                row_html.append(f"<tr>{cells}</tr>")
            blocks.append(
                '<div class="table-scroll"><table><thead><tr>'
                f"{header_html}</tr></thead><tbody>{''.join(row_html)}"
                "</tbody></table></div>"
            )
            continue

        list_match = re.match(r"^\s*([-*+]|\d+[.)])\s+(.+)$", lines[index])
        if list_match:
            ordered = list_match.group(1)[0].isdigit()
            tag = "ol" if ordered else "ul"
            items: list[str] = []
            while index < len(lines):
                item_match = re.match(r"^\s*([-*+]|\d+[.)])\s+(.+)$", lines[index])
                if not item_match or item_match.group(1)[0].isdigit() != ordered:
                    break
                items.append(f"<li>{_render_inline_markdown(item_match.group(2))}</li>")
                index += 1
            blocks.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue

        if line.startswith(">"):
            quote_lines: list[str] = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote_lines.append(lines[index].strip()[1:].strip())
                index += 1
            quote_html = "<br>".join(_render_inline_markdown(item) for item in quote_lines)
            blocks.append(f"<blockquote>{quote_html}</blockquote>")
            continue

        paragraph = [line]
        index += 1
        while index < len(lines) and lines[index].strip():
            candidate = lines[index].strip()
            if (
                re.match(r"^(#{1,6})\s+", candidate)
                or candidate.startswith("```")
                or candidate.startswith(">")
                or re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[index])
                or re.fullmatch(r"(?:-{3,}|_{3,}|\*{3,})", candidate)
            ):
                break
            paragraph.append(candidate)
            index += 1
        blocks.append(f"<p>{_render_inline_markdown(' '.join(paragraph))}</p>")

    return "\n".join(blocks)


def _build_report_html(
    report_markdown: str, date_iso: str, *, title_prefix: str = "NHL Weekly Edge & Refinement Report"
) -> str:
    title = html.escape(f"{title_prefix} ({date_iso})")
    rendered_report = render_markdown_html(report_markdown)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <title>{title}</title>
  <style>
    :root {{ color-scheme: light dark; font-family: system-ui, sans-serif; }}
    * {{ box-sizing: border-box; }}
    html, body {{ height: 100%; margin: 0; }}
    body {{ background: #101820; color: #e8eef2; }}
    .report-scroll {{ height: 100vh; overflow: auto; overscroll-behavior: contain; }}
    main {{ max-width: 1100px; margin: 0 auto; padding: 1.5rem; line-height: 1.65; }}
    h1, h2, h3 {{ line-height: 1.25; color: #f3f7fa; }}
    a {{ color: #80d5ff; }}
    .table-scroll {{ max-width: 100%; overflow-x: auto; margin: 1rem 0; }}
    table {{ border-collapse: collapse; min-width: 100%; }}
    th, td {{ border: 1px solid #52616b; padding: .55rem .7rem; text-align: left; }}
    th {{ background: #20313d; }}
    tr:nth-child(even) {{ background: #172630; }}
    blockquote {{ margin: 1rem 0; padding: .2rem 1rem; border-left: 3px solid #80d5ff; }}
    code, pre {{ background: #20313d; border-radius: 4px; }}
    code {{ padding: .1rem .25rem; }}
    pre {{ overflow-x: auto; padding: 1rem; }}
    hr {{ border: 0; border-top: 1px solid #52616b; }}
    @media (max-width: 600px) {{ main {{ padding: 1rem; }} }}
  </style>
</head>
<body>
  <div class="report-scroll">
    <main>{rendered_report}</main>
  </div>
</body>
</html>
"""


def _send_analyst_email(
    date_iso: str,
    report_markdown: str,
    *,
    subject_prefix: str = "NHL Edge & Refinement Weekly Report",
) -> None:
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    smtp_username = os.getenv("SMTP_USERNAME", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    email_from = os.getenv("EMAIL_FROM", "").strip() or smtp_username
    recipients = [addr.strip() for addr in os.getenv("EMAIL_TO", "").split(",") if addr.strip()]
    use_ssl = os.getenv("SMTP_USE_SSL", "").strip().lower() in {"1", "true", "yes", "on"} or (
        smtp_port == 465
    )

    if not smtp_host or not email_from or not recipients:
        raise ValueError(
            "SMTP_HOST, EMAIL_FROM (or SMTP_USERNAME), and EMAIL_TO are required for --send-email."
        )

    msg = EmailMessage()
    msg["Subject"] = f"{subject_prefix} - {date_iso}"
    msg["From"] = email_from
    msg["To"] = ", ".join(recipients)
    msg.set_content(report_markdown)

    ssl_context = ssl.create_default_context()
    if use_ssl:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30, context=ssl_context) as server:
            if smtp_username and smtp_password:
                server.login(smtp_username, smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.ehlo()
            server.starttls(context=ssl_context)
            server.ehlo()
            if smtp_username and smtp_password:
                server.login(smtp_username, smtp_password)
            server.send_message(msg)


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
    rows = load_analyst_bet_rows(bets_csv)

    # Prioritize newest games first when capping polite network fetches.
    ordered_entries = [(r.date, r.game_url) for r in reversed(rows) if r.game_url]
    contexts_by_url = enrich_matchup_contexts(
        ordered_entries,
        analyst_cache_dir,
        betting_cache_dir=betting_cache_dir,
        allow_network=allow_scrape,
        max_network_fetches=max_network_fetches,
    )

    snapshot = compute_snapshot(rows, contexts_by_url, date_iso=target_date)
    appendix = render_deterministic_appendix(snapshot)

    agent_analysis = ""
    used_llm = False
    if use_llm and rows:
        agent = build_analyst_agent(
            rows,
            contexts_by_url,
            client=client,
            feedback=load_feedback(output_dir / FEEDBACK_FILENAME),
        )
        prompt = (
            f"Run the weekly NHL betting edge audit for {target_date}. "
            f"There are {len(rows)} rows in bets.csv and {len(contexts_by_url)} enriched "
            "matchup contexts cached/scraped. Inspect the metrics, simulate Round-Robin leg "
            "structures, test Challenger thresholds, inspect notable game contexts, and "
            "summarize actionable refinements.\n"
            + render_suggestions_context(
                output_dir / SUGGESTIONS_FILENAME, source="weekly", max_items=10
            )
        )
        try:
            agent_analysis, raw_suggestions = extract_suggestions(agent.ask(prompt).strip())
            record_suggestions(
                output_dir / SUGGESTIONS_FILENAME,
                raw_suggestions,
                source="weekly",
                date_iso=target_date,
                rows=rows,
            )
            used_llm = True
        except Exception as exc:
            print(
                f"[nhl-analyst] LLM synthesis unavailable; using deterministic report: {exc}",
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
        f"# NHL Weekly Edge & Refinement Report ({target_date})\n\n{agent_analysis}\n\n{appendix}"
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    date_slug = target_date.replace("-", "_")
    report_path = output_dir / f"NHL_ANALYST_REPORT_{date_slug}.md"
    report_html_path = output_dir / f"NHL_ANALYST_REPORT_{date_slug}.html"
    snapshot_path = output_dir / f"NHL_ANALYST_SNAPSHOT_{date_slug}.json"

    report_html = _build_report_html(report_markdown, target_date)
    report_path.write_text(report_markdown, encoding="utf-8")
    report_html_path.write_text(report_html, encoding="utf-8")
    snapshot_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")

    email_sent = False
    if send_email:
        _send_analyst_email(target_date, report_markdown)
        email_sent = True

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
