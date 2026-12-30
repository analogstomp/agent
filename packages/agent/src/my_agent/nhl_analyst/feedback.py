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
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

FEEDBACK_FILENAME = "feedback.json"
PRESET_CATEGORIES = ("style", "technical", "content")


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


def add_feedback(
    path: Path, category: str, note: str, *, today: date | None = None
) -> FeedbackEntry:
    """Append an active entry dated today with the next ``<category>-NNN`` id."""
    category = category.strip().lower()
    note = note.strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", category):
        raise ValueError(f"Invalid category: {category!r}")
    if not note:
        raise ValueError("Suggestion text is required.")
    payload = (
        json.loads(path.read_text(encoding="utf-8"))
        if path.exists()
        else {"version": 1, "entries": []}
    )
    entries = payload.setdefault("entries", [])
    pattern = re.compile(rf"{re.escape(category)}-(\d+)")
    numbers = [int(m.group(1)) for e in entries if (m := pattern.fullmatch(str(e.get("id", ""))))]
    entry = FeedbackEntry(
        id=f"{category}-{max(numbers, default=0) + 1:03d}",
        category=category,
        note=note,
        added=(today or date.today()).isoformat(),
        active=True,
    )
    entries.append(
        {
            "id": entry.id,
            "category": entry.category,
            "note": entry.note,
            "added": entry.added,
            "active": True,
        }
    )
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return entry
