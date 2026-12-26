"""LL-39, number 18: the AI may not add a filter nobody asked for, also when the question is not about times. No Ollama.

Every expected number comes from SQL written by hand and run with sqlite3 on the real demo tickets, not from the app.
Q39 is the SQL Qwen really wrote in the eval. The other wrong SQL is written from the description of the fault.
"""
import pytest

from ask_checks import UNASKED_FILTER
from tests.test_ask_checks import Replies
from tests.test_llm_cache import cache, saved_count  # noqa: F401  (cache is a fixture)
from tests.test_status_words import NETWORK, OPEN
from tests.test_time_checks import ask, count, demo, demo_db, refused, truth  # noqa: F401  (demo and demo_db are fixtures)

import ask_checks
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
    assert ask(monkeypatch, question, bad) == (truth(demo, good), None, 1)  # code removes it, the AI is not asked again


Q39 = ("SELECT COUNT(*) AS count FROM tickets WHERE status NOT IN ('Resolved', 'Closed') AND created_at BETWEEN '2026-09-01' AND '2026-11-30' "
       "AND category IN ('Network & Connectivity') AND response_sla_status LIKE '%breach%' AND resolution_sla_status LIKE '%breach%'")


def test_q39_code_removes_both_filters_and_keeps_the_rest(demo, monkeypatch):  # noqa: F811
    assert truth(demo, Q39) == [[0]] and truth(demo, count(f"{OPEN} AND {NETWORK}")) == [[1]]
    chat = Replies(monkeypatch, Q39)
    sql, df, error = ask_data.answer_question("network backlog")
    assert error is None and df.values.tolist() == [[1]] and len(chat.prompts) == 1
    assert ask_checks.take_apart(sql).parts == ["status not in ('Resolved', 'Closed')", "category in ('Network & Connectivity')"]  # LL-40: the dates go too


# Two problems: the wrong status and two filters nobody asked for
TWO = count(f"status != 'Closed' AND {HARDWARE} AND assigned_team = 'IAM Support' AND channel = 'Email'")


def test_with_a_second_problem_the_ai_is_told_every_filter_to_remove(demo, monkeypatch):  # noqa: F811
    good = count(f"{OPEN} AND {HARDWARE}")
    chat = Replies(monkeypatch, TWO, good)
    _, df, error = ask_data.answer_question("active hardware tickets")
    assert error is None and df.values.tolist() == truth(demo, good) == [[1]] and len(chat.prompts) == 2
    assert "remove every filter on assigned_team and every filter on channel" in chat.notes(1)
    assert "means exactly" in chat.notes(1)


def test_a_second_try_that_keeps_one_of_them_is_refused(demo, monkeypatch):  # noqa: F811
    for second in (TWO, count(f"{OPEN} AND {HARDWARE} AND assigned_team = 'IAM Support'"), "CANNOT_ANSWER"):
        result = ask(monkeypatch, "active hardware tickets", TWO, second)
        assert refused(result) and result[2] == 2, second


def test_the_second_try_may_not_drop_what_was_asked_for(demo, monkeypatch):  # noqa: F811
    bad = count(f"status = 'Resolved' AND {P2} AND {NETWORK} AND channel = 'Email'")
    question = "how many open P2 network tickets"
    assert ask(monkeypatch, question, bad, count(f"{OPEN} AND {P2} AND {NETWORK}"))[1:] == (None, 2)
    for second in (f"{OPEN} AND {P2}", f"{OPEN} AND {NETWORK}"):
        assert refused(ask(monkeypatch, question, bad, count(second))), second
    dates = count(f"{OPEN} AND {P2} AND {NETWORK} AND created_at > '2026-10-01'")  # LL-40: this range changes nothing here
    assert ask(monkeypatch, question, bad, dates) == ([[0]], None, 2) and truth(demo, count(f"{OPEN} AND {P2} AND {NETWORK}")) == [[0]]


@pytest.mark.parametrize("check", ["_check_sql", "_same_question"])
def test_the_sql_without_the_filters_is_checked_again(cache, demo, monkeypatch, check):  # noqa: F811
    real = ask_data._check_sql
    if check == "_check_sql":  # only the SQL that code wrote fails
        monkeypatch.setattr(ask_data, "_check_sql", lambda q, sql: real(q, sql) if "Cloud Ops" in sql else (sql, "", "unsafe"))
    else:
        monkeypatch.setattr(ask_data, "_same_question", lambda *a: False)
    rows, error, calls = ask(monkeypatch, "how many P2 tickets", count(f"{P2} AND assigned_team = 'Cloud Ops'"))
    assert rows is None and str(error) == UNASKED_FILTER and calls == 1 and saved_count() == 0


def test_a_saved_sql_is_repaired_and_saved_again(cache, demo, monkeypatch):  # noqa: F811
    question = "how many P2 tickets"
    prompt = ask_data._sql_prompt(question, ask_data.get_schema())
    ask_data.llm_cache.save("text_to_sql", ask_data.OLLAMA_MODEL, ask_data.SQL_OPTIONS, prompt, count(f"{P2} AND channel = 'Email'"))
    Replies(monkeypatch)  # no reply: asking the AI fails the test
    for saved in (False, True):  # the first answer is new, the next one comes from the cache
        info = {}
        sql, df, error = ask_data.answer_question(question, cache_info=info)
        assert error is None and df.values.tolist() == truth(demo, count(P2)) and "channel" not in sql
        assert bool(info.get("saved_at")) is saved


def test_a_group_question_too(demo, monkeypatch):  # noqa: F811
    sql = "SELECT assigned_team, COUNT(*) AS count FROM tickets{} GROUP BY assigned_team ORDER BY count DESC"
    bad, good = sql.format(" WHERE channel = 'Phone'"), sql.format("")
    assert ask(monkeypatch, "tickets by team", bad) == (truth(demo, good), None, 1)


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
    assert refused(ask(monkeypatch, "active hardware tickets", TWO, TWO)) and saved_count() == 0
