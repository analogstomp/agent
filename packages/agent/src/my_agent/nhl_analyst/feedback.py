"""Reader-feedback context addendums appended to the NHL analyst system instruction.

Big-picture role:
    Allows an operator to steer future weekly and monthly LLM reports without editing
    Python code by placing active notes in `packages/nhl-betting/data/analyst/feedback.json`.

Dependencies:
    - Called by `my_agent.nhl_analyst.analyst.run_weekly_analysis` and
      `my_agent.nhl_analyst.monthly.run_monthly_analysis`.
    - Reads `data/analyst/feedback.json` (no runtime dependency on `nhl_betting`).

Schema (``feedback.json``)::

    {
      "version": 1,
      "entries": [
        {
          "id": "style-001",            # unique, stable identifier
          "category": "style",          # free-form label (style, content, technical, ...)
          "note": "Guidance text.",     # the addendum shown to the agent
          "added": "2026-12-26",        # ISO date (optional)
          "active": true                # false retires an entry without deleting (optional)
        }
      ]
    }

Categories are intentionally not enforced; new ones are grouped automatically.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

FEEDBACK_FILENAME = "feedback.json"


@dataclass(frozen=True, slots=True)
class FeedbackEntry:
    """A single piece of categorized feedback."""

    id: str
    category: str
    note: str
    added: str = ""
    active: bool = True


def load_feedback(path: Path) -> list[FeedbackEntry]:
    """Load active feedback entries; a missing file yields no entries."""
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    entries: list[FeedbackEntry] = []
    seen: set[str] = set()
    for raw in payload.get("entries", []):
        entry = FeedbackEntry(
            id=str(raw["id"]).strip(),
            category=str(raw["category"]).strip().lower(),
            note=str(raw["note"]).strip(),
            added=str(raw.get("added", "")),
            active=bool(raw.get("active", True)),
        )
        if not entry.id or not entry.category or not entry.note:
            raise ValueError(f"Feedback entry requires id, category, and note: {raw!r}")
        if entry.id in seen:
            raise ValueError(f"Duplicate feedback id: {entry.id}")
        seen.add(entry.id)
        if entry.active:
            entries.append(entry)
    return entries


def render_feedback_addendum(entries: list[FeedbackEntry]) -> str:
    """Render entries as a system-instruction addendum grouped by category."""
    if not entries:
        return ""
    grouped: dict[str, list[FeedbackEntry]] = defaultdict(list)
    for entry in entries:
        grouped[entry.category].append(entry)
    lines = [
        "",
        "Reader feedback addendum (apply to this and future reports; "
        "these refine, not override, the rules above):",
    ]
    for category, items in grouped.items():
        lines.append(f"- {category}:")
        lines.extend(f"  * {item.note}" for item in items)
    return "\n".join(lines) + "\n"
