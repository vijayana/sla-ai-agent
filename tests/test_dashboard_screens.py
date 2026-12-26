"""LL-33: the dashboard screens, driven through Streamlit's AppTest on the fixture DB (no Ollama)."""
import os
import sqlite3
import time

import pandas as pd
import pytest
import streamlit as st

import ask_data
import executive_brief
import llm_cache
import llm_log
from auto_triage import SUGGESTIONS
from config import APP_VERSION
from conftest import FakeResponse
from tests.test_dashboard_cache import app, ask, texts  # noqa: F401  (app is a fixture)

ACTIONS = ("TOP 3 ACTIONS:\n1. Review the queue with Infrastructure Team.\n"
           "2. Ask Customer Operations what slowed its late tickets.\n3. Coach Infrastructure Team on triage.\n")


@pytest.fixture
def at(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(executive_brief.requests, "post",
                        lambda *a, **k: FakeResponse({"response": ACTIONS, "eval_count": 9}))
    return app[0]


def widget(elements, label):
    return next(e for e in elements if e.label == label)


def click(at, label):
    widget(at.button, label).click()
    at.run()
    assert not at.exception


def triage(at, title, desc, category=None):
    widget(at.text_input, "Ticket Title:").input(title)
    widget(at.text_area, "Description:").input(desc)
    if category:
        widget(at.selectbox, "Category:").select(category)
    click(at, "🚀 Triage This Ticket")


def metric(at, label):
    return [m.value for m in at.metric if m.label == label]


def similar_ids(at):
    """Ticket ids in the similar tickets table: the only one with these columns in this order."""
    [table] = [d.value for d in at.dataframe if list(d.value.columns[:3]) == ["ticket_id", "category", "assigned_team"]]
    return table["ticket_id"].tolist()


def test_a_brief_does_not_shrink_the_triage_categories(at):
    before = widget(at.selectbox, "Category:").options
    click(at, "✨ Generate Weekly Brief")  # last 7 days: three of the five categories
    assert "Executive Summary" in texts(at.subheader)
    assert widget(at.selectbox, "Category:").options == before and "Database & Storage" in before


def test_triage_without_a_category_follows_the_ticket_text(at):
    assert widget(at.selectbox, "Category:").value is None
    triage(at, "VPN", "vpn connectivity drops")
    assert metric(at, "Suggested Team") == ["Infrastructure Team"]
    assert SUGGESTIONS["Network & Connectivity"] in texts(at.success)
    assert similar_ids(at) == ["INC-2"]


def test_a_chosen_category_still_decides(at):
    triage(at, "VPN", "vpn connectivity drops", "Billing & Account")
    assert metric(at, "Suggested Team") == ["Customer Operations"]
    assert SUGGESTIONS["Billing & Account"] in texts(at.success)
    assert similar_ids(at) == ["INC-8", "INC-3"]


def test_triage_reason_is_normal_text(at):
    triage(at, "Payment failed", "invoice still unpaid")
    assert "Keyword found: 'payment failed'" in texts(at.markdown) and not metric(at, "Reason")


def test_results_stay_when_another_tab_is_used(at):
    ask(at)
    click(at, "✨ Generate Weekly Brief")
    triage(at, "VPN", "vpn connectivity drops")
    widget(at.selectbox, "Pick Ticket ID:").select("INC-4")  # Breach Explainer
    at.run()
    assert not at.exception
    assert "Answer to: How many tickets?" in texts(at.caption)
    assert "Coach Infrastructure Team on triage." in texts(at.markdown)
    assert metric(at, "Suggested Team") == ["Infrastructure Team"]


def test_an_old_brief_is_not_shown_under_a_new_period(at):
    click(at, "✨ Generate Weekly Brief")
    assert "Last 7 days of data" in texts(at.caption)
    widget(at.radio, "Period:").set_value("All data")
    at.run()
    assert "Executive Summary" not in texts(at.subheader) and "Last 7 days of data" not in texts(at.caption)
    click(at, "✨ Generate Weekly Brief")
    assert "Breached Tickets (showing 2 of 2)" in texts(at.subheader)


def test_enter_submits_the_question(at):
    # AppTest can't press a key: Enter submits a form that has enter_to_submit and this button
    box, button = at.text_input(key="ask_q"), at.button(key="ask_btn")
    assert box.form_id == button.form_id == "ask_form"
    [form] = [b.proto.form for b in at.main if b.type == "form" and b.proto.form.form_id == "ask_form"]
    assert form.enter_to_submit


def test_generate_again_asks_the_question_on_screen(app):  # noqa: F811
    at, chat = app
    ask(at, "How many tickets?")
    ask(at, "How many tickets?")  # now a saved answer, so the button is shown
    at.text_input(key="ask_q").input("Something else")
    at.button(key="ask_again_btn").click()
    at.run()
    assert not at.exception and chat.calls == 2
    assert "Answer to: How many tickets?" in texts(at.caption)


def test_a_failed_call_leaves_no_old_answer(app, monkeypatch):  # noqa: F811
    at, chat = app
    ask(at, "How many tickets?")

    def down(**kwargs):
        raise ConnectionError("refused")
    monkeypatch.setattr("ask_data.ollama.chat", down)
    at.text_input(key="ask_q").input("Another question")
    at.button(key="ask_btn").click()
    at.run()
    # One clear message, and the tabs after this one still load
    assert not at.exception and "Check that Ollama is running" in texts(at.error)
    assert widget(at.button, "🚀 Triage This Ticket") and metric(at, "LLM Calls")
    at.run()  # any later click
    assert "Answer to: How many tickets?" not in texts(at.caption)


def test_no_team_selected_gives_one_message_and_no_charts(at):
    assert len(at.get("plotly_chart")) == 4 and "SLA Overview (all tickets)" in texts(at.subheader)
    widget(at.multiselect, "Team").set_value([])
    at.run()
    assert not at.exception and len(at.get("plotly_chart")) == 0
    assert len([i for i in at.info if "No tickets match the filters" in i.value]) == 1
    assert metric(at, "Total Tickets") == ["8"]


# ---------- LL-34: times in the browser's time zone, filters on a phone ----------
@pytest.fixture
def machine_in_new_york():
    """A machine zone that is neither UTC nor Kuala Lumpur, so the fallback can be told apart."""
    before = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    yield
    os.environ.pop("TZ") if before is None else os.environ.update(TZ=before)
    time.tzset()


@pytest.mark.parametrize("zone,shown", [
    ("Asia/Kuala_Lumpur", "2026-12-24 04:30"),  # the next day there
    (None, "2026-12-23 15:30"), ("", "2026-12-23 15:30"), ("Mars/Phobos", "2026-12-23 15:30"),
    ("../etc/passwd", "2026-12-23 15:30")])
def test_every_time_is_in_the_browsers_zone(app, monkeypatch, machine_in_new_york, zone, shown):  # noqa: F811
    at, _ = app
    utc = "2026-12-23T20:30:00+00:00"
    llm_log._insert("llm_calls", {"ts": utc, "feature": "good", "latency_ms": 5, "ok": 1, "output_tokens": 1})
    llm_log._insert("llm_calls", {"ts": utc, "feature": "bad", "latency_ms": 5, "ok": 0, "error": "refused"})
    llm_log._insert("eval_runs", {"ts": utc, "model": "m", "passed": 1, "total": 1, "failed_questions": ""})
    monkeypatch.setattr(ask_data, "answer_question", lambda q, refresh, cache_info: (
        cache_info.update(saved_at=utc), ("SELECT 1", ask_data.run_query("SELECT 1"), None))[1])
    at.context = {"timezone": zone}
    ask(at)
    assert f"Saved answer from {shown}" in texts(at.caption)
    assert f"Last accuracy test: {shown}:00 with m" in texts(at.caption)
    tables = [d.value for d in at.dataframe if "ts" in d.value.columns]
    assert [t["ts"].tolist() for t in tables] == [[f"{shown}:00"], [f"{shown}:00"] * 2]  # failures, calls


def test_times_are_stored_in_utc(app):  # noqa: F811
    at, _ = app
    at.context = {"timezone": "Asia/Kuala_Lumpur"}
    ask(at)
    for db, sql in ((llm_log.LOG_DB, "SELECT ts FROM llm_calls"), (llm_cache.CACHE_DB, "SELECT saved_at FROM answers")):
        with sqlite3.connect(db) as conn:
            [(stored,)] = conn.execute(sql).fetchall()
        assert stored.endswith("+00:00")


def test_every_filter_shows_all_its_values_on_a_phone(at):
    # AppTest has no layout: this checks the two settings, a real browser checks the result
    assert len(at.multiselect) == 3 and all(m.proto.wrap for m in at.multiselect)
    assert any("stMultiSelect" in h.proto.body and "max-height: none" in h.proto.body for h in at.get("html"))


def test_the_version_stands_alone_and_the_data_is_named(at):
    """The simulated pilot looks for exactly "Version x.y.z" before it starts."""
    captions = [c.value for c in at.caption]
    assert f"Version {APP_VERSION}" in captions and "Data: demo tickets" in captions


# ---------- Breach Risk (LL-40) ----------

def risk_table(at):
    return next((d.value for d in at.dataframe if "Prediction" in d.value.columns), None)


def look_back(at, day, clock="12:00"):
    at.radio(key="risk_view").set_value("Look back")
    at.run()
    at.date_input(key="risk_day").set_value(pd.Timestamp(day).date())
    at.time_input(key="risk_time").set_value(pd.Timestamp(f"{day} {clock}").time())
    at.run()
    assert not at.exception


def test_breach_risk_now(at):
    """INC-4 was opened on 28 Nov 12:00 with 8 hours; the latest time in the data is 29 Nov 15:30."""
    table = risk_table(at)
    assert table["Ticket"].tolist() == ["INC-4"] and "What happened" not in table
    assert table["Reason"].tolist() == ["Open for 27.5 hours. The target was 8.0 hours."]
    assert "29 Nov 2026 at 15:30, the latest time in the data" in texts(at.caption)
    assert "more open" not in texts(at.caption)  # INC-4 is stored as Breached, so the Dashboard counts it already


def test_looking_back(at):
    look_back(at, "2026-11-23", "12:30")
    table = risk_table(at)
    assert table[["Ticket", "Prediction", "What happened"]].values.tolist() == [["INC-1", "Watch", "Breached"]]  # 210 of 240 minutes: 87%
    look_back(at, "2026-11-23", "12:45")
    assert risk_table(at)["Prediction"].tolist() == ["Likely to breach"]
    look_back(at, "2026-09-20")
    assert risk_table(at) is None and "No tickets were open" in texts(at.info)


def test_the_score_on_the_tab(at):
    [table] = [t.value for t in at.table]
    assert table["Reached it, and then breached"].tolist() == ["1 of 2 (50%)", "1 of 2 (50%)"]  # INC-1, and INC-7 stored as At Risk after 2000 of 1440
    assert "1 of 7 (14%) finished tickets the stored result does not fit" in texts(at.warning)


def change(at, sql):
    with sqlite3.connect("itsm.db") as c:
        c.execute(sql)
    c.close()
    st.cache_data.clear()
    at.run()
    assert not at.exception


def test_both_tabs_name_the_late_open_tickets(at):
    change(at, "UPDATE tickets SET resolution_sla_status = 'At Risk' WHERE ticket_id = 'INC-4'")
    note = "1 more open ticket is past the resolution target and not in the 1 breached"
    assert texts(at.caption).count(note) == 2
    look_back(at, "2026-11-23")
    assert texts(at.caption).count(note) == 1  # the Dashboard only


@pytest.mark.parametrize("stored", ["At Risk", "Breached"])
def test_every_tab_works_with_a_ticket_without_a_first_response(at, stored):
    change(at, f"UPDATE tickets SET first_response_at = NULL, actual_response_mins = NULL, response_sla_status = '{stored}' WHERE ticket_id = 'INC-4'")
    assert risk_table(at)["Ticket"].tolist() == ["INC-4"]
    widget(at.selectbox, "Pick Ticket ID:").select("INC-4")  # Breached on resolution
    at.run()
    assert "First Response: not yet" in texts(at.markdown) and "NaT" not in texts(at.markdown)
    assert ("No first response yet (target 30 mins)" in texts(at.info)) is (stored == "Breached")
    click(at, "✨ Generate Weekly Brief")
    assert "Executive Summary" in texts(at.subheader)
    triage(at, "VPN", "vpn connectivity drops")
    assert metric(at, "Suggested Team") == ["Infrastructure Team"]


def test_an_average_response_time_leaves_that_ticket_out(app):  # noqa: F811
    at, chat = app
    change(at, "UPDATE tickets SET actual_response_mins = NULL WHERE ticket_id = 'INC-4'")
    chat.reply = "SELECT AVG(actual_response_mins) AS average FROM tickets"
    ask(at, "What is the average response time?")
    assert metric(at, "average") == ["37.14"]  # (40 + 10 + 60 + 100 + 5 + 30 + 15) / 7
