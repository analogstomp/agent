"""Markdown-to-HTML rendering and deterministic appendix formatting for NHL analyst reports.

Big-picture role:
    Extracted from `nhl_analyst.analyst` so weekly (`analyst.py`) and monthly (`monthly.py`)
    pipelines share one public report-rendering module without private cross-imports.

Dependencies:
    - Callers: `my_agent.nhl_analyst.analyst`, `my_agent.nhl_analyst.monthly`.
    - Downstream consumer: generated `.html` files are converted to Wix Ricos by
      `packages/nhl-betting/src/nhl_betting/wix_cms.py`.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit


def _format_pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def render_deterministic_appendix(snapshot: Mapping[str, Any]) -> str:
    """Format deterministic summary tables from a weekly or monthly telemetry snapshot."""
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
            f"| {label.replace('_', '-')} | {stats['budget_per_slate_units']}u "
            f"| {stats['slates_played']} | {stats['winning_slates']} "
            f"| {stats['total_staked_units']:.2f}u "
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


def build_report_html(
    report_markdown: str,
    date_iso: str,
    *,
    title_prefix: str = "NHL Weekly Edge & Refinement Report",
) -> str:
    """Wrap rendered Markdown HTML in a self-contained responsive document."""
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
