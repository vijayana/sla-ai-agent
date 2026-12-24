"""LL-33: the dashboard screens, driven through Streamlit's AppTest on the fixture DB (no Ollama)."""
import pytest

import executive_brief
from auto_triage import SUGGESTIONS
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
