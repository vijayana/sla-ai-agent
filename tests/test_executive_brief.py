from datetime import datetime

import pytest

import executive_brief
import llm_summary
from conftest import FakeResponse
from executive_brief import (
    generate_brief_narrative, get_breach_breakdown, get_breached_tickets, get_weekly_stats,
)


class FixedNow(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 11, 30, 12, 0, 0)


def test_weekly_stats_all_data(patch_db):
    stats, label, df = get_weekly_stats(days=None)
    assert label == "All data"
    assert stats["total"] == 8
    assert stats["breached"] == 2
    assert stats["compliance"] == 75.0


def test_weekly_stats_last_7_days(patch_db, monkeypatch):
    monkeypatch.setattr(executive_brief, "datetime", FixedNow)
    stats, label, _ = get_weekly_stats(days=7)
    assert stats["total"] == 5  # INC-1..5, created 23-29 Nov
    assert label == "Last 7 days (2026-11-23 to 2026-11-30)"


def test_weekly_stats_empty_window(patch_db, monkeypatch):
    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 6, 1)
    monkeypatch.setattr(executive_brief, "datetime", Later)
    stats, _, df = get_weekly_stats(days=7)
    assert stats is None and df.empty


def test_breach_breakdown_and_table(tickets_df):
    bd = get_breach_breakdown(tickets_df)
    assert bd["by_team"] == {"Infrastructure Team": 1, "Customer Operations": 1}
    assert get_breached_tickets(tickets_df)["ticket_id"].tolist() == ["INC-1", "INC-4"]


STATS = {"total": 10, "breached": 2, "compliance": 80.0, "avg_resolution": 100.0, "avg_csat": 4.2}
BREAKDOWN = {"by_team": {"A": 2}, "by_priority": {}, "by_category": {}}


def test_narrative_parses_llm_output(monkeypatch):
    text = "EXECUTIVE SUMMARY:\nAll good.\n\nTOP 3 ACTIONS:\n1. Fix A\n2. Fix B\n3. Fix C\n"
    monkeypatch.setattr(executive_brief.requests, "post", lambda *a, **k: FakeResponse({"response": text}))
    summary, actions = generate_brief_narrative(STATS, BREAKDOWN)
    assert summary == "All good."
    assert actions == ["Fix A", "Fix B", "Fix C"]


def test_narrative_pads_missing_actions(monkeypatch):
    text = "EXECUTIVE SUMMARY:\nOk.\nTOP 3 ACTIONS:\n1. Only one\n"
    monkeypatch.setattr(executive_brief.requests, "post", lambda *a, **k: FakeResponse({"response": text}))
    _, actions = generate_brief_narrative(STATS, BREAKDOWN)
    assert len(actions) == 3 and actions[0] == "Only one"


def test_narrative_falls_back_when_ollama_down(monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("refused")
    monkeypatch.setattr(executive_brief.requests, "post", boom)
    summary, actions = generate_brief_narrative(STATS, BREAKDOWN)
    assert "10 tickets with 80.0% compliance" in summary
    assert len(actions) == 3


@pytest.mark.parametrize("payload,expected", [
    ({"response": "hi"}, "hi"),
    ({}, "No response from AI"),
])
def test_llm_summary(monkeypatch, payload, expected):
    monkeypatch.setattr(llm_summary.requests, "post", lambda *a, **k: FakeResponse(payload))
    assert llm_summary.get_llm_summary("p") == expected


def test_llm_summary_ollama_down(monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("refused")
    monkeypatch.setattr(llm_summary.requests, "post", boom)
    assert llm_summary.get_llm_summary("p").startswith("Error connecting to Ollama")
