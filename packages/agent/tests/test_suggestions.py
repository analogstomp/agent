"""Offline tests for the shared suggestion box."""

from __future__ import annotations

from pathlib import Path

from my_agent.nhl_analyst.analytics import AnalystBetRow
from my_agent.nhl_analyst.suggestions import (
    extract_suggestions,
    load_suggestions,
    priority_score,
    record_suggestions,
    render_suggestions_context,
)


def _item(**overrides):
    item = {
        "key": "Tighten Ties 9",
        "kind": "threshold_change",
        "title": "Tighten ties",
        "rationale": "r",
        "evidence": {"sample_size": 80, "metric": "ROI", "effect": "+5%"},
        "proposal": {"summary": "s", "steps": ["a"], "files": [], "acceptance_criteria": ["b"]},
        "tags": {"confidence": "high", "impact": "medium", "effort": "low"},
    }
    item.update(overrides)
    return item


def test_extract_strips_block_and_tolerates_bad_json() -> None:
    text, items = extract_suggestions('Report\n```suggestions\n[{"key": "a"}]\n```\n')
    assert text == "Report" and items == [{"key": "a"}]
    text, items = extract_suggestions("Report\n```suggestions\n{oops\n```")
    assert text == "Report" and items == []


def test_monthly_endorsement_outweighs_weekly_and_dedupes(tmp_path: Path) -> None:
    path = tmp_path / "suggestions.json"
    record_suggestions(path, [_item()], source="weekly", date_iso="2026-12-21", rows=[])
    weekly_score = priority_score(load_suggestions(path)[0])
    record_suggestions(path, [_item()], source="monthly", date_iso="2026-12-26", rows=[])

    entries = load_suggestions(path)
    assert len(entries) == 1
    assert entries[0]["key"] == "tighten-ties-9"
    assert [e["source"] for e in entries[0]["endorsements"]] == ["weekly", "monthly"]
    assert priority_score(entries[0]) > weekly_score
    assert "tighten-ties-9" in render_suggestions_context(path, source="weekly", max_items=5)


def test_source_rules_and_confidence_cap(tmp_path: Path) -> None:
    path = tmp_path / "suggestions.json"
    alt = _item(key="alt", kind="alt_model", alt_model={"name": "n", "rule": {"min_tot_ties": 9}})
    small = _item(key="small", evidence={"sample_size": 10})
    weak = _item(key="weak", tags={"confidence": "low", "impact": "low", "effort": "low"})

    record_suggestions(path, [alt, weak], source="weekly", date_iso="2026-12-21", rows=[])
    assert load_suggestions(path) == []  # weekly: no alt_model, no low-confidence

    rows: list[AnalystBetRow] = []
    record_suggestions(path, [alt, small], source="monthly", date_iso="2026-12-26", rows=rows)
    entries = {e["key"]: e for e in load_suggestions(path)}
    assert entries["alt"]["alt_model"]["backtest"]["filters"]["min_tot_ties"] == 9
    assert entries["small"]["tags"]["confidence"] == "medium"
