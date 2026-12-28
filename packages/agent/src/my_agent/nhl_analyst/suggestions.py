"""Suggestion box shared by the weekly and monthly analysts.

Big-picture role:
    Persistent improvement backlog stored at `packages/nhl-betting/data/analyst/suggestions.json`.
    Weekly (`nhl-analyst`) and monthly (`nhl-monthly-analyst`) runs read top open entries to
    avoid duplicates, endorse existing proposals, and register new code/model proposals
    (including deterministic `alt_model` backtests recomputed via `analytics.py`).

Dependencies:
    - Uses `my_agent.nhl_analyst.analytics` (`AnalystBetRow`, `run_challenger_backtest`).
    - Called by `my_agent.nhl_analyst.analyst` and `my_agent.nhl_analyst.monthly`.
    - Tested by `packages/agent/tests/test_suggestions.py`.

Schema (``suggestions.json``)::

    {
      "version": 1,
      "entries": [
        {
          "id": "sug-2026-12-26-monthly-01",   # assigned by code
          "key": "tighten-tot-ties-9",         # stable slug chosen by the analyst; repeating it
                                               # endorses the existing entry instead of duplicating
          "kind": "threshold_change",          # threshold_change | model_change | alt_model |
                                               # allocation | data | process | reporting
          "title": "Tighten tie threshold to tot_ties >= 9",
          "rationale": "Why, in plain language.",
          "evidence": {"sample_size": 64, "metric": "tie ROI", "effect": "+12% vs champion"},
          "proposal": {                        # written so an implementer can act without context
            "summary": "One-sentence change.",
            "steps": ["Concrete step 1", "Concrete step 2"],
            "files": ["packages/nhl-betting/src/nhl_betting/constants.py"],
            "acceptance_criteria": ["Daily report applies the new threshold", "Tests pass"]
          },
          "alt_model": {                       # only for kind == alt_model
            "name": "Division-weighted recency",
            "hypothesis": "...",
            "rule": {"min_tot_ties": 9, "division_only": true},   # run_challenger_rule params
            "backtest": {...}                  # recomputed by code from `rule`, never LLM-trusted
          },
          "tags": {"confidence": "high", "impact": "medium", "effort": "low"},
          "endorsements": [                    # one per source/date that raised or repeated it
            {"source": "monthly", "date": "2026-12-26", "confidence": "high"}
          ],
          "created": "2026-12-26",
          "status": "open",                    # open|accepted|implemented|rejected|superseded
          "resolution": {"by": "", "date": "", "note": ""}
        }
      ]
    }

Analysts emit a fenced ``suggestions`` block containing a JSON array of entries (only ``key``,
``kind``, ``title``, ``rationale``, ``evidence``, ``proposal``, ``tags`` and, for alt models,
``alt_model``); ``source`` and weighting come from the workflow, not the model.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from my_agent.nhl_analyst.analytics import AnalystBetRow, run_challenger_backtest

SUGGESTIONS_FILENAME = "suggestions.json"
SCHEMA_VERSION = 1

KINDS = (
    "threshold_change",
    "model_change",
    "alt_model",
    "allocation",
    "data",
    "process",
    "reporting",
)
LEVELS = ("low", "medium", "high")
STATUSES = ("open", "accepted", "implemented", "rejected", "superseded")
LEVEL_VALUE = {"low": 1, "medium": 2, "high": 3}
RULE_KEYS = (
    "min_tot_ties",
    "min_recent_ties",
    "min_tot_overs",
    "min_recent_overs",
    "division_only",
)

# Monthly sees deeper evidence, so its tags count for more when ranking.
SOURCE_WEIGHT = {"weekly": 1.0, "monthly": 1.5}
# Weekly proposes only strong, small changes; monthly may develop alternative models.
SOURCE_LIMITS = {"weekly": 3, "monthly": 8}
SOURCE_KINDS = {
    "weekly": tuple(k for k in KINDS if k != "alt_model"),
    "monthly": KINDS,
}
MIN_STRONG_SAMPLE = 50

_BLOCK_PATTERN = re.compile(r"```suggestions[ \t]*\n(.*?)\n[ \t]*```", re.DOTALL)
_SLUG_PATTERN = re.compile(r"[^a-z0-9]+")

SUGGESTION_PROMPT_GUIDE = """
SUGGESTION BOX:
- After your report, you may append ONE fenced block tagged `suggestions` holding a JSON array
  (omit it if nothing is strong enough). It is parsed by code and removed from the report.
- Each item: {"key": stable-kebab-slug, "kind": one of %(kinds)s, "title", "rationale",
  "evidence": {"sample_size": int, "metric": str, "effect": str},
  "proposal": {"summary", "steps": [..], "files": [..], "acceptance_criteria": [..]},
  "tags": {"confidence": low|medium|high, "impact": low|medium|high, "effort": low|medium|high}}.
- Write the proposal so an engineer with no report context could implement it.
- Be honest with tags: confidence "high" requires sample_size >= %(strong)d. Weighting is
  computed from your tags, the source workflow, and sample size.
- Reuse the `key` of an open suggestion listed below to endorse it rather than duplicating it.
- Limit: at most %(limit)d items. %(extra)s
"""

WEEKLY_EXTRA = (
    "Weekly may propose model changes only when the evidence is strong; "
    "do not propose alt_model entries."
)
MONTHLY_EXTRA = (
    "Monthly should develop 1-3 alternative betting models (kind alt_model). Each needs "
    '"alt_model": {"name", "hypothesis", "rule": {run_challenger_rule params: '
    + ", ".join(RULE_KEYS)
    + "}}; test the rule with run_challenger_rule first. Code re-runs the backtest itself. "
    "Models that cannot be expressed as those filters may omit `rule` and describe the "
    "qualitative logic in the proposal."
)


def _slug(value: str) -> str:
    return _SLUG_PATTERN.sub("-", value.lower()).strip("-")[:60]


def _level(value: Any, default: str = "low") -> str:
    text = str(value or "").strip().lower()
    return text if text in LEVELS else default


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, str):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def load_suggestions(path: Path) -> list[dict[str, Any]]:
    """Load all suggestion entries; a missing file yields none."""
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    entries = payload.get("entries", [])
    ids = [e["id"] for e in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate suggestion id in suggestions.json")
    return list(entries)


def save_suggestions(path: Path, entries: Sequence[Mapping[str, Any]]) -> None:
    """Atomically write suggestions JSON via a temp file and `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps({"version": SCHEMA_VERSION, "entries": list(entries)}, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def priority_score(entry: Mapping[str, Any]) -> float:
    """Rank = impact x sum(source weight x confidence over endorsements) x sample-size factor."""
    impact = LEVEL_VALUE[_level(entry.get("tags", {}).get("impact"))]
    support = sum(
        SOURCE_WEIGHT.get(e.get("source", ""), 1.0) * LEVEL_VALUE[_level(e.get("confidence"))]
        for e in entry.get("endorsements", [])
    )
    try:
        sample = int(entry.get("evidence", {}).get("sample_size") or 0)
    except (TypeError, ValueError):
        sample = 0
    sample_factor = 1.0 if sample >= MIN_STRONG_SAMPLE else 0.5
    return round(impact * support * sample_factor, 2)


def extract_suggestions(report_text: str) -> tuple[str, list[Any]]:
    """Split a fenced ``suggestions`` block (if any) from the report; bad JSON yields no items."""
    match = _BLOCK_PATTERN.search(report_text)
    if not match:
        return report_text, []
    cleaned = (report_text[: match.start()] + report_text[match.end() :]).strip()
    try:
        parsed = json.loads(match.group(1))
    except json.JSONDecodeError:
        return cleaned, []
    return cleaned, parsed if isinstance(parsed, list) else []


def _normalize(raw: Any, *, source: str, rows: Sequence[AnalystBetRow]) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    kind = str(raw.get("kind", "")).strip().lower()
    title = str(raw.get("title", "")).strip()
    key = _slug(str(raw.get("key") or title))
    if kind not in SOURCE_KINDS[source] or not title or not key:
        return None

    evidence_raw = raw.get("evidence") if isinstance(raw.get("evidence"), Mapping) else {}
    try:
        sample = max(0, int(evidence_raw.get("sample_size") or 0))
    except (TypeError, ValueError):
        sample = 0
    tags_raw = raw.get("tags") if isinstance(raw.get("tags"), Mapping) else {}
    confidence = _level(tags_raw.get("confidence"))
    if sample < MIN_STRONG_SAMPLE and confidence == "high":
        confidence = "medium"
    if source == "weekly" and confidence == "low":
        return None  # weekly only proposes strong changes

    proposal_raw = raw.get("proposal") if isinstance(raw.get("proposal"), Mapping) else {}
    entry: dict[str, Any] = {
        "key": key,
        "kind": kind,
        "title": title,
        "rationale": str(raw.get("rationale", "")).strip(),
        "evidence": {
            "sample_size": sample,
            "metric": str(evidence_raw.get("metric", "")).strip(),
            "effect": str(evidence_raw.get("effect", "")).strip(),
        },
        "proposal": {
            "summary": str(proposal_raw.get("summary", "")).strip(),
            "steps": _str_list(proposal_raw.get("steps")),
            "files": _str_list(proposal_raw.get("files")),
            "acceptance_criteria": _str_list(proposal_raw.get("acceptance_criteria")),
        },
        "tags": {
            "confidence": confidence,
            "impact": _level(tags_raw.get("impact")),
            "effort": _level(tags_raw.get("effort")),
        },
    }

    if kind == "alt_model":
        model_raw = raw.get("alt_model") if isinstance(raw.get("alt_model"), Mapping) else {}
        rule_raw = model_raw.get("rule") if isinstance(model_raw.get("rule"), Mapping) else {}
        rule: dict[str, Any] = {}
        for name in RULE_KEYS:
            value = rule_raw.get(name)
            if value is None:
                continue
            if name == "division_only":
                rule[name] = bool(value)
            else:
                try:
                    rule[name] = int(value)
                except (TypeError, ValueError):
                    continue
        alt_model: dict[str, Any] = {
            "name": str(model_raw.get("name", "")).strip() or title,
            "hypothesis": str(model_raw.get("hypothesis", "")).strip(),
            "rule": rule,
        }
        if rule:
            alt_model["backtest"] = run_challenger_backtest(rows, **rule)
        entry["alt_model"] = alt_model
    return entry


def record_suggestions(
    path: Path,
    raw_items: Sequence[Any],
    *,
    source: str,
    date_iso: str,
    rows: Sequence[AnalystBetRow],
) -> list[dict[str, Any]]:
    """Validate and merge raw analyst items; repeated keys endorse existing open entries."""
    if source not in SOURCE_WEIGHT:
        raise ValueError(f"Unknown suggestion source: {source}")
    entries = load_suggestions(path)
    by_key = {e["key"]: e for e in entries if e.get("status", "open") == "open"}
    touched: list[dict[str, Any]] = []
    new_count = sum(1 for e in entries if e["id"].startswith(f"sug-{date_iso}-{source}-"))

    for raw in list(raw_items)[: SOURCE_LIMITS[source]]:
        normalized = _normalize(raw, source=source, rows=rows)
        if normalized is None:
            continue
        endorsement = {
            "source": source,
            "date": date_iso,
            "confidence": normalized["tags"]["confidence"],
        }
        existing = by_key.get(normalized["key"])
        if existing is not None:
            if not any(
                e.get("source") == source and e.get("date") == date_iso
                for e in existing["endorsements"]
            ):
                existing["endorsements"].append(endorsement)
            touched.append(existing)
            continue
        new_count += 1
        normalized.update(
            {
                "id": f"sug-{date_iso}-{source}-{new_count:02d}",
                "endorsements": [endorsement],
                "created": date_iso,
                "status": "open",
                "resolution": {"by": "", "date": "", "note": ""},
            }
        )
        entries.append(normalized)
        by_key[normalized["key"]] = normalized
        touched.append(normalized)

    if touched:
        save_suggestions(path, entries)
    return touched


def render_suggestions_context(path: Path, *, source: str, max_items: int) -> str:
    """Prompt section: the output guide plus top-weighted open suggestions to avoid duplicates."""
    guide = SUGGESTION_PROMPT_GUIDE % {
        "kinds": ", ".join(SOURCE_KINDS[source]),
        "strong": MIN_STRONG_SAMPLE,
        "limit": SOURCE_LIMITS[source],
        "extra": MONTHLY_EXTRA if source == "monthly" else WEEKLY_EXTRA,
    }
    open_entries = sorted(
        (e for e in load_suggestions(path) if e.get("status", "open") == "open"),
        key=priority_score,
        reverse=True,
    )[:max_items]
    lines = [guide.rstrip(), "", "Open suggestions (highest weighted first):"]
    if not open_entries:
        lines.append("- none")
    for entry in open_entries:
        sources = "/".join(sorted({e["source"] for e in entry["endorsements"]}))
        lines.append(
            f"- key={entry['key']} [{entry['kind']}] {entry['title']} "
            f"(score {priority_score(entry)}, raised by {sources})"
        )
    return "\n".join(lines) + "\n"
