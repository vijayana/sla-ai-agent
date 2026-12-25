"""LL-39, number 18: the AI may not add a filter nobody asked for, also when the question is not about times. No Ollama.

Every expected number comes from SQL written by hand and run with sqlite3 on the real demo tickets, not from the app.
The wrong SQL is written from the description of the fault: the SQL Qwen really wrote was not saved.
"""
import pytest

from ask_checks import UNASKED_FILTER
from tests.test_ask_checks import Replies
from tests.test_llm_cache import cache, saved_count  # noqa: F401  (cache is a fixture)
from tests.test_status_words import NETWORK, OPEN
from tests.test_time_checks import ask, count, demo, demo_db, refused, truth  # noqa: F401  (demo and demo_db are fixtures)

import ask_data

HARDWARE, P2 = "category = 'Hardware & Endpoint'", "priority = 'P2 - High'"
BREACHED = "resolution_sla_status = 'Breached'"
FAULTS = [
    ("active hardware tickets", f"{OPEN} AND {HARDWARE}", "assigned_team = 'IAM Support'"),
    ("active hardware tickets", f"{OPEN} AND {HARDWARE}", BREACHED),
    ("network backlog", f"{OPEN} AND {NETWORK}", BREACHED),
    ("network backlog", f"{OPEN} AND {NETWORK}", "channel = 'Email' AND assigned_team = 'Cloud Ops'"),
    ("how many P2 tickets", P2, "assigned_team = 'Cloud Ops'"),
    ("how many P2 tickets", P2, "status = 'Closed'"),
    ("how many P2 tickets breached", f"{P2} AND {BREACHED}", "channel IN ('Email', 'Phone')"),
    ("how many tickets by email in october", "channel = 'Email' AND strftime('%m', created_at) = '10'", "priority LIKE '%High%'"),
    ("how many network tickets", NETWORK, "client_account = 'Crestview Financial'"),
    ("how many network tickets", NETWORK, "assigned_agent = 'Kenji Sato'"),
]


@pytest.mark.parametrize("question,right,extra", FAULTS)
def test_an_added_filter_is_never_shown(demo, monkeypatch, question, right, extra):  # noqa: F811
    good, bad = count(right), count(f"{right} AND {extra}")
    assert truth(demo, good) != truth(demo, bad)
    assert ask(monkeypatch, question, good) == (truth(demo, good), None, 1)
    assert ask(monkeypatch, question, bad, good) == (truth(demo, good), None, 2)
    for second in (bad, "CANNOT_ANSWER"):
        rows, error, _ = ask(monkeypatch, question, bad, second)
        assert rows is None and str(error) == UNASKED_FILTER


def test_the_second_try_may_not_drop_what_was_asked_for(demo, monkeypatch):  # noqa: F811
    bad = count(f"{P2} AND {NETWORK} AND channel = 'Email'")
    question = "how many P2 network tickets"
    for second in (count(P2), count(NETWORK), count(f"{P2} AND {NETWORK} AND created_at > '2026-10-01'")):
        assert refused(ask(monkeypatch, question, bad, second)), second


def test_the_second_try_is_told_which_filter(demo, monkeypatch):  # noqa: F811
    chat = Replies(monkeypatch, count(f"{P2} AND assigned_team = 'Cloud Ops'"), count(P2))
    ask_data.answer_question("how many P2 tickets")
    assert "only because it filters on assigned_team. Write the same SQL without that filter" in chat.notes(1)


def test_a_group_question_too(demo, monkeypatch):  # noqa: F811
    sql = "SELECT assigned_team, COUNT(*) AS count FROM tickets{} GROUP BY assigned_team ORDER BY count DESC"
    bad, good = sql.format(" WHERE channel = 'Phone'"), sql.format("")
    assert ask(monkeypatch, "tickets by team", bad, good) == (truth(demo, good), None, 2)


@pytest.mark.parametrize("question,where", [
    ("laptop tickets", HARDWARE),                                # unknown word: it may be the reason
    ("how many secuirty tickets breached", f"category = 'Security & Compliance' AND {BREACHED}"),  # a typo
    ("urgent tickets", "priority = 'P1 - Critical'"),
    ("compliance tickets", "category = 'Security & Compliance'"),  # a general word that is part of the value
    ("support tickets", "assigned_team = 'IAM Support'"),
    ("how many tickets for cloud ops", "assigned_team = 'Cloud Ops'"), ("db tickets", "category = 'Database & Storage'"),
    ("critical tickets", "priority = 'P1 - Critical'"), ("late tickets", BREACHED), ("tickets of kenji", "assigned_agent = 'Kenji Sato'"),
    ("crestview tickets by phone", "client_account = 'Crestview Financial' AND channel = 'Phone'"),
    ("how many tickets are pending", "status = 'Pending Vendor'")])
def test_a_filter_that_was_asked_for_stays(demo, monkeypatch, question, where):  # noqa: F811
    assert ask(monkeypatch, question, count(where)) == (truth(demo, count(where)), None, 1)


def test_a_filter_that_changes_nothing_is_left_alone(demo, monkeypatch):  # noqa: F811
    sql = count(f"{OPEN} AND {HARDWARE} AND category IS NOT NULL AND channel != ''")
    assert ask(monkeypatch, "active hardware tickets", sql) == (truth(demo, sql), None, 1)


def test_one_side_of_an_or_is_refused(demo, monkeypatch):  # noqa: F811
    assert refused(ask(monkeypatch, "how many network tickets", count(f"({NETWORK} OR assigned_team = 'Cloud Ops')")))


def test_sql_code_cannot_take_apart_is_shown_as_before(demo, monkeypatch):  # noqa: F811
    sql = "SELECT assigned_team, COUNT(*) AS n FROM tickets GROUP BY assigned_team HAVING n > 40"
    assert ask(monkeypatch, "teams with more than 40 tickets", sql) == (truth(demo, sql), None, 1)


def test_a_refused_answer_is_not_saved(cache, demo, monkeypatch):  # noqa: F811
    bad = count(f"{P2} AND channel = 'Email'")
    assert refused(ask(monkeypatch, "how many P2 tickets", bad, bad)) and saved_count() == 0
