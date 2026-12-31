"""Helpers for parsing over/under lines and goal totals from Covers pages.

Big-picture role:
    Shared O/U line extraction and linescore summation utilities used both at pregame
    scrape time (`scraper.py`) to record `BetRow.line` and at postgame review time
    (`reviewer.py`) to grade `over` bets even when Covers omits the `O/U (Margin)` cell.

Dependencies:
    - External: `beautifulsoup4`.
    - Callers: `nhl_betting.scraper`, `nhl_betting.reviewer`.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

_NUM = r"\d{1,2}(?:\.\d)?"
_LINE_SIDE_FIRST_RE = re.compile(rf"^\s*({_NUM})\s*([ou])\b(?:\s*\(([^)]*)\))?", re.IGNORECASE)
_LINE_SIDE_LAST_RE = re.compile(rf"^\s*([ou])\s*({_NUM})\b(?:\s*\(([^)]*)\))?", re.IGNORECASE)
_LABELLED_LINE_RE = re.compile(
    rf"(?:over\s*/\s*under|o\s*/\s*u|totals?)\b[^0-9]{{0,25}}?({_NUM})\b", re.IGNORECASE
)
_PERIOD_HEADERS = {"1", "2", "3", "1ST", "2ND", "3RD", "OT", "2OT", "3OT", "SO"}
_TOTAL_HEADERS = {"T", "TOTAL", "F", "FINAL"}
MIN_LINE = 3.0
MAX_LINE = 10.0


def parse_ou_cell(text: str) -> tuple[str | None, str | None, str | None]:
    """Parse a cell like '5.5o (1.5)', 'o5.5' or '7u' into (side, line, margin)."""
    for regex, side_idx, line_idx in ((_LINE_SIDE_FIRST_RE, 2, 1), (_LINE_SIDE_LAST_RE, 1, 2)):
        match = regex.match(text)
        if match:
            return match.group(side_idx).lower(), match.group(line_idx), match.group(3)
    return None, None, None


def format_over_line(line: str | float | None) -> str:
    """Format a numeric line as the stored over label (e.g. 'o5.5')."""
    if line is None or line == "":
        return ""
    return f"o{float(line):g}"


def line_value(label: str) -> float | None:
    """Return the numeric part of a stored line such as 'o5.5'."""
    match = re.search(_NUM, label or "")
    return float(match.group(0)) if match else None


def _plausible(value: str) -> bool:
    return MIN_LINE <= float(value) <= MAX_LINE


def _text_excluding_classes(soup: BeautifulSoup, skip_classes: tuple[str, ...]) -> str:
    """Collect document text while ignoring descendants of `skip_classes` non-destructively."""
    if not skip_classes:
        return soup.get_text(" ", strip=True)
    chunks: list[str] = []
    for node in soup.find_all(string=True):
        text = str(node).strip()
        if not text:
            continue
        if any(node.find_parent(class_=name) for name in skip_classes):
            continue
        chunks.append(text)
    return " ".join(chunks)


def extract_total_line(soup: BeautifulSoup, *, skip_classes: tuple[str, ...] = ()) -> str | None:
    """Best-effort extraction of the game total line (e.g. '5.5') from a Covers page."""
    for table in soup.find_all("table"):
        if any(table.find_parent(class_=name) for name in skip_classes):
            continue
        headers = [th.get_text(" ", strip=True) for th in table.find_all("th")]
        ou_idx = next((i for i, h in enumerate(headers) if "O/U" in h.upper()), None)
        if ou_idx is None:
            continue
        for row in table.find_all("tr"):
            cells = [td.get_text(" ", strip=True) for td in row.find_all("td")]
            if len(cells) > ou_idx:
                _, line, _ = parse_ou_cell(cells[ou_idx])
                if line and _plausible(line):
                    return line

    text = _text_excluding_classes(soup, skip_classes)
    for match in _LABELLED_LINE_RE.finditer(text):
        if _plausible(match.group(1)):
            return match.group(1)
    return None


def extract_total_goals(soup: BeautifulSoup) -> int | None:
    """Return the final goal total, counting the shootout winner's goal like sportsbooks do."""
    for table in soup.find_all("table"):
        first_row = table.find("tr")
        if first_row is None:
            continue
        headers = [th.get_text(" ", strip=True).upper() for th in first_row.find_all("th")]
        total_idx = [i for i, h in enumerate(headers) if h in _TOTAL_HEADERS]
        period_idx = total_idx or [i for i, h in enumerate(headers) if h in _PERIOD_HEADERS]
        if len([h for h in headers if h in {"1", "2", "3", "1ST", "2ND", "3RD"}]) < 2:
            continue
        data_rows = [
            row.find_all(["th", "td"]) for row in table.find_all("tr") if row.find("td") is not None
        ]
        if len(data_rows) < 2:
            continue
        sums = [_sum_cells(cells, period_idx) for cells in data_rows[:2]]
        if all(value >= 0 for value in sums):
            return sum(sums)
    return None


def _sum_cells(cells: list[Tag], indices: list[int]) -> int:
    total = 0
    for idx in indices:
        if idx >= len(cells):
            return -1
        value = cells[idx].get_text(strip=True)
        if value in {"", "-"}:
            continue
        if not value.isdigit():
            return -1
        total += int(value)
    return total
