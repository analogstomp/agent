"""Form-style CLI for adding reader feedback to ``feedback.json``.

Usage:
    nhl-feedback                                   # interactive prompts
    nhl-feedback -c style -n "Shorten the intro."  # non-interactive
    nhl-feedback -c other --other "tone" -n "..."  # custom category

The entry date is today and the entry is active on creation.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from my_agent.nhl_analyst.feedback import FEEDBACK_FILENAME, PRESET_CATEGORIES, add_feedback

OTHER = "other"
DEFAULT_PATH = Path("packages/nhl-betting/data/analyst") / FEEDBACK_FILENAME


def _prompt_category() -> tuple[str, str]:
    options = [*PRESET_CATEGORIES, OTHER]
    for i, name in enumerate(options, 1):
        print(f"  {i}. {name}" + (" (specify)" if name == OTHER else ""))
    while True:
        choice = input("Category [number or name]: ").strip().lower()
        if choice.isdigit() and 1 <= int(choice) <= len(options):
            choice = options[int(choice) - 1]
        if choice in options:
            break
        print("Invalid choice.")
    other = input("Specify category: ").strip() if choice == OTHER else ""
    return choice, other


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Add an entry to feedback.json.")
    parser.add_argument("-c", "--category", choices=[*PRESET_CATEGORIES, OTHER])
    parser.add_argument("--other", default="", help="Category name when --category other.")
    parser.add_argument("-n", "--note", help="Suggestion text.")
    parser.add_argument("--file", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args(argv)

    category, other, note = args.category, args.other, args.note
    if not category:
        category, other = _prompt_category()
    if not note:
        note = input("Suggestion: ")
    if category == OTHER:
        category = other
    try:
        entry = add_feedback(args.file, category, note)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Added {entry.id} ({entry.added}, active) to {args.file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
