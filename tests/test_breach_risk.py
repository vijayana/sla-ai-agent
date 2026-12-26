"""LL-40: which open tickets will breach? Rules in code, no AI.

The numbers for September and October (205, 38, 78, 47) come from SQL written by hand on the demo tickets.
"""
import re
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

import breach_risk as br
import pilot_sim

NOW = pd.Timestamp("2026-10-20 12:00")
CLOCK = pd.Timestamp("2026-12-26 10:00")


def ticket(name, opened, target=1000, status="In Progress", resolved=None, result="At Risk", minutes=None, **more):
    """A made-up ticket. opened: minutes before NOW; resolved: minutes after it was opened."""
    created = NOW - pd.Timedelta(minutes=opened)
    return {"ticket_id": name, "priority": "P3 - Medium", "assigned_team": "Cloud Ops", "status": status, "created_at": created,
            "first_response_at": created, "resolved_at": pd.NaT if resolved is None else created + pd.Timedelta(minutes=resolved),
            "resolution_sla_target_mins": target, "actual_resolution_mins": resolved if minutes is None else minutes,
            "resolution_sla_status": result} | more


def table(*tickets, when=NOW, now=NOW):
    return br.risk(pd.DataFrame(tickets), when, now).set_index("Ticket")


@pytest.fixture(scope="module")
def demo():
    df = pilot_sim.load_tickets()
    return df.assign(**{c: pd.to_datetime(df[c]) for c in ("created_at", "first_response_at", "resolved_at")})


# ---------- The levels ----------

@pytest.mark.parametrize("minutes,level", [
    (0, br.ON_TRACK), (749, br.ON_TRACK), (750, br.WATCH), (899, br.WATCH), (900, br.LIKELY), (1000, br.LIKELY), (1001, br.LATE), (90_000, br.LATE)])
def test_the_edges_of_each_level(minutes, level):
    assert table(ticket("A", minutes)).loc["A", "Prediction"] == level


@pytest.mark.parametrize("target", [0, None, -5])
def test_without_a_target_it_says_so(target):
    row = table(ticket("A", 100, target=target), ticket("B", 100)).loc["A"]
    assert row["Prediction"] == br.CANT_TELL and row["Reason"] == "This ticket has no resolution target."


@pytest.mark.parametrize("minutes,reason", [
    (360, "Open for 6.0 of its 24.0 hours (25%). The first warning starts at 75%."),
    (1152, "Open for 19.2 of its 24.0 hours (80%). 4.8 hours left."),
    (1293, "Open for 21.6 of its 24.0 hours (89%). 2.5 hours left."),  # 89.8%: never "90%" next to Watch
    (1325, "Open for 22.1 of its 24.0 hours (92%). 1.9 hours left."),
    (1800, "Open for 30.0 hours. The target was 24.0 hours.")])
def test_every_ticket_has_a_reason(minutes, reason):
    assert table(ticket("A", minutes, target=1440)).loc["A", "Reason"] == reason


def test_the_most_urgent_ticket_comes_first():
    rows = [ticket("late", 1500), ticket("fine", 10), ticket("later", 5000), ticket("no target", 10, target=0), ticket("watch", 800),
            ticket("soon", 910), ticket("sooner", 990)]
    assert list(table(*rows).index) == ["sooner", "soon", "watch", "later", "late", "fine", "no target"]


# ---------- Which tickets are open ----------

def test_only_open_tickets_are_shown():
    rows = [ticket("open", 100), ticket("vendor", 100, status="Pending Vendor"), ticket("done", 100, status="Resolved", resolved=50),
            ticket("closed", 100, status="Closed", resolved=50), ticket("reopened", 100, resolved=50), ticket("future", -100),
            ticket("no date", 100, created_at=pd.NaT)]
    assert sorted(table(*rows).index) == ["open", "reopened", "vendor"]


def test_a_finished_ticket_with_a_mistyped_date_is_not_open():
    wrong = ticket("typo", 5000, status="Closed", resolved=50, resolved_at=pd.Timestamp("2062-10-20"))
    tickets = pd.DataFrame([wrong, ticket("open", 100)])
    now = br.data_now(tickets, CLOCK)
    assert list(br.risk(tickets, now, now)["Ticket"]) == ["open"]


def test_no_open_tickets():
    assert table(ticket("A", 100, status="Closed", resolved=50)).empty


def test_now_is_the_latest_time_in_the_data():
    tickets = pd.DataFrame([ticket("A", 100), ticket("B", 5000, status="Closed", resolved=4990)])
    assert br.data_now(tickets, CLOCK) == NOW - pd.Timedelta(minutes=10)
    typo = pd.DataFrame([ticket("A", 100), ticket("B", 100, created_at=pd.Timestamp("2062-01-01"))])
    assert br.data_now(typo, CLOCK) == NOW - pd.Timedelta(minutes=100)
    assert br.data_now(pd.DataFrame([ticket("A", 100, created_at=pd.NaT, first_response_at=pd.NaT)]), CLOCK) == CLOCK


def test_an_open_ticket_without_a_first_response():
    assert table(ticket("A", 800, first_response_at=pd.NaT, actual_response_mins=None)).loc["A", "Prediction"] == br.WATCH


# ---------- Looking back ----------

def test_looking_back_shows_what_was_open_then_and_what_happened():
    then = NOW - pd.Timedelta(minutes=2000)
    rows = [ticket("late", 2950, status="Closed", resolved=1200, result="Breached"), ticket("in time", 2800, status="Resolved", resolved=990, result="Met"),
            ticket("done before", 4000, status="Closed", resolved=1500, result="Breached"), ticket("still open", 2100), ticket("not yet", 1000)]
    seen = table(*rows, when=then)
    assert seen["What happened"].to_dict() == {"late": "Breached", "in time": "Met", "still open": "Still open"}
    assert seen["Prediction"].to_dict() == {"late": br.LIKELY, "in time": br.WATCH, "still open": br.ON_TRACK}
    assert "What happened" not in table(*rows)


def test_a_prediction_never_uses_what_happened_later(demo):
    """Everything after the chosen time is replaced; no prediction or reason may change."""
    for day in ("2026-09-10 12:00", "2026-10-07 23:00", "2026-10-15 18:00"):
        when, now = pd.Timestamp(day), br.data_now(demo, CLOCK)
        other = demo[demo["created_at"] <= when].copy()
        later = other["resolved_at"].isna() | (other["resolved_at"] > when)
        other.loc[later, "resolved_at"] = when + pd.Timedelta(minutes=1)
        other.loc[later, ["resolution_sla_status", "actual_resolution_mins", "csat_score_1_5", "status"]] = ["Met", 1.0, 5.0, "Closed"]
        columns = ["Ticket", "Prediction", "Reason"]
        real, changed = br.risk(demo, when, now)[columns], br.risk(other, when, now)[columns]
        assert len(real) > 1 and real.values.tolist() == changed.values.tolist(), day


# ---------- Is it right? ----------

BY_HAND = """SELECT COUNT(*), SUM(resolution_sla_status = 'Breached') FROM tickets WHERE status IN ('Resolved', 'Closed')
             AND created_at < '2026-11-01' AND actual_resolution_mins * 100 >= ? * resolution_sla_target_mins"""


def test_the_score_for_september_and_october(demo):
    early = demo[demo["created_at"] < "2026-11-01"]
    with sqlite3.connect(":memory:") as c:
        early.to_sql("tickets", c, index=False)
        by_hand = {mark: c.execute(BY_HAND, (mark,)).fetchone() for mark in (0, 75, 90)}
    c.close()
    assert by_hand == {0: (205, 38), 75: (78, 38), 90: (47, 38)}
    score = br.score(early, CLOCK)
    assert (score["finished"], score["breached"], score["unclear"]) == (205, 38, 0)
    assert score["marks"] == {75: {"reached": 78, "breached": 38, "missed": 0}, 90: {"reached": 47, "breached": 38, "missed": 0}}


def test_the_score_counts_only_tickets_finished_by_then():
    rows = pd.DataFrame([ticket("A", 5000, status="Closed", resolved=1100, result="Breached"), ticket("B", 5000, status="Closed", resolved=950, result="Met"),
                         ticket("C", 5000, status="Closed", resolved=100, result="Met"), ticket("open", 5000),
                         ticket("no target", 5000, target=0, status="Closed", resolved=9, result="Met")])
    score = br.score(rows, NOW)
    assert (score["finished"], score["breached"]) == (3, 1) and score["marks"][90] == {"reached": 2, "breached": 1, "missed": 0}
    assert br.score(rows, NOW - pd.Timedelta(minutes=4500))["finished"] == 1
    empty = br.score(rows, NOW - pd.Timedelta(days=99))
    assert empty["finished"] == 0 and empty["marks"][75] == {"reached": 0, "breached": 0, "missed": 0}


def test_results_that_do_not_fit_the_dates_are_counted():
    """A paused SLA clock: 9000 minutes between the dates, 5 stored. And a breach that never reached the mark by its dates."""
    rows = pd.DataFrame([ticket("paused", 9999, status="Closed", resolved=9000, minutes=5, result="Met"),
                         ticket("early breach", 9999, status="Closed", resolved=10, result="Breached"),
                         ticket("paused, same result", 9999, status="Closed", resolved=500, minutes=300, result="Met"),
                         ticket("rounded", 9999, status="Closed", resolved=100, minutes=100.6, result="Met"),
                         ticket("good", 9999, status="Closed", resolved=100, result="Met")])
    score = br.score(rows, NOW)
    assert score["unclear"] == 3 and score["marks"][75] == {"reached": 1, "breached": 0, "missed": 1}


def test_the_printed_table(tmp_path, monkeypatch, capsys):
    path = tmp_path / "t.db"
    with sqlite3.connect(path) as c:
        pd.DataFrame([ticket("A", 5000, status="Closed", resolved=1100, result="Breached"), ticket("B", 5000, status="Closed", resolved=950, result="Met"),
                      ticket("open", 50_000)]).to_sql("tickets", c, index=False)
    c.close()
    monkeypatch.setattr(br, "TICKETS_DB", str(path))
    br.main()
    lines = capsys.readouterr().out.splitlines()
    assert [re.split(r"\s{2,}", line.strip()) for line in lines if line.startswith(("2026", "All"))] == [
        ["2026-10", "2", "1", "1 of 2 (50%)", "1 of 2 (50%)", "0", "0"], ["All", "2", "1", "1 of 2 (50%)", "1 of 2 (50%)", "0", "0"]]


def test_no_ai_is_used():
    text = Path(br.__file__).read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import|from) (ollama|prompts|ask_data|insights|llm_\w+)", text, re.M)
