from datetime import datetime

import pytest

import executive_brief
import llm_summary
from conftest import FakeResponse
from executive_brief import (
    generate_brief_narrative, get_breach_breakdown, get_breached_tickets, get_weekly_stats,
)


def test_weekly_stats_all_data(patch_db):
    stats, label, df = get_weekly_stats(days=None)
    assert label == "All data"
    assert stats["total"] == 8
    assert stats["breached"] == 2
    assert stats["compliance"] == 75.0


def test_weekly_stats_counts_back_from_newest_ticket(patch_db):
    # Newest fixture ticket is 2026-11-29; 7 calendar days back is 2026-11-23
    stats, label, df = get_weekly_stats(days=7)
    assert sorted(df["ticket_id"]) == ["INC-1", "INC-2", "INC-3", "INC-4", "INC-5"]
    assert stats["total"] == 5
    assert label == "Last 7 days of data (2026-11-23 to 2026-11-29)"


def test_weekly_stats_ignores_todays_date(patch_db, monkeypatch):
    # Old demo data must still give a full week, whatever today is
    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 6, 1)
    monkeypatch.setattr(executive_brief, "datetime", Later, raising=False)
    stats, _, _ = get_weekly_stats(days=7)
    assert stats["total"] == 5


def test_weekly_stats_window_size(patch_db):
    stats, label, _ = get_weekly_stats(days=1)
    assert stats["total"] == 1  # only INC-5 on 2026-11-29
    assert label == "Last 1 days of data (2026-11-29 to 2026-11-29)"


def test_weekly_stats_empty_table(patch_db):
    import sqlite3
    with sqlite3.connect(patch_db) as c:
        c.execute("DELETE FROM tickets")
    c.close()
    stats, label, df = get_weekly_stats(days=7)
    assert stats is None and df.empty
    assert label == "Last 7 days of data (no tickets)"


def test_breach_breakdown_and_table(tickets_df):
    bd = get_breach_breakdown(tickets_df)
    assert bd["by_team"] == {"Infrastructure Team": 1, "Customer Operations": 1}
    assert get_breached_tickets(tickets_df)["ticket_id"].tolist() == ["INC-1", "INC-4"]


STATS = {"period": "All data", "total": 10, "breached": 2, "compliance": 80.0, "avg_resolution": 100.0, "avg_csat": 4.2}
BREAKDOWN = {"by_team": {"A": 2}, "by_priority": {}, "by_category": {}}


def test_narrative_parses_llm_output(monkeypatch):
    text = "EXECUTIVE SUMMARY:\nAll good.\n\nTOP 3 ACTIONS:\n1. Fix A\n2. Fix B\n3. Fix C\n"
    monkeypatch.setattr(executive_brief.requests, "post", lambda *a, **k: FakeResponse({"response": text}))
    summary, actions = generate_brief_narrative(STATS, BREAKDOWN)
    assert summary == "All good."
    assert actions == ["Fix A", "Fix B", "Fix C"]


def test_prompt_names_the_period(monkeypatch, patch_db):
    # LL-30: every brief said "this week", also for 30 days and all data
    sent = []

    def post(*a, **k):
        sent.append(k["json"]["prompt"])
        return FakeResponse({"response": "x"})
    monkeypatch.setattr(executive_brief.requests, "post", post)
    for days in (7, 30, None):
        stats, label, df = get_weekly_stats(days=days)
        generate_brief_narrative(stats, get_breach_breakdown(df))
        assert f"<data>\nPeriod: {label}\n" in sent[-1]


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
    assert summary.startswith("All data:") and "week" not in summary.lower()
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
