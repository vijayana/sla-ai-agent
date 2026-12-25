"""LL-38, number 16: with a status word, the AI may not drop a category, team or name from the question. No Ollama.

Every expected number comes from SQL written by hand and run with sqlite3 on the real demo tickets, not from the app.
"""
import re
import sqlite3

import pytest

import ask_data
from tests.test_ask_checks import Replies
from tests.test_llm_cache import cache, saved_count  # noqa: F401  (cache is a fixture)
from tests.test_status_words import CLOSED, FINISHED, NETWORK, OCTOBER, OPEN, SHARE
from tests.test_time_checks import ask, count, demo, demo_db, refused, truth  # noqa: F401  (demo and demo_db are fixtures)

BILLING, P2 = "category = 'Billing & Account'", "priority = 'P2 - High'"
CLOUD_OPS, CLOUD = "assigned_team = 'Cloud Ops'", "category = 'Cloud Infrastructure'"
KENJI, CRESTVIEW = "assigned_agent = 'Kenji Sato'", "client_account = 'Crestview Financial'"


# ---------- A dropped condition ----------

@pytest.mark.parametrize("question,status,condition", [
    ("active network tickets", OPEN, NETWORK), ("unfinished network tickets", OPEN, NETWORK), ("how many active network tickets", OPEN, NETWORK),
    ("open NETWORK tickets", OPEN, NETWORK), ("open network & connectivity tickets", OPEN, NETWORK), ("tickets not closed yet for network", OPEN, NETWORK),
    ("active billing tickets", OPEN, BILLING), ("solved hardware tickets", FINISHED, "category = 'Hardware & Endpoint'"),
    ("how many open bugs", OPEN, "category = 'Application Bug'"), ("closed security tickets", CLOSED, "category = 'Security & Compliance'"),
    ("open P2 tickets", OPEN, P2), ("open p2s", OPEN, P2), ("open high priority tickets", OPEN, P2), ("open priority 2 tickets", OPEN, P2),
    ("open tickets with priority high", OPEN, P2), ("open permission tickets", OPEN, "category = 'Access & Permissions'"),
    ("solved sec ops tickets", FINISHED, "assigned_team = 'SecOps Team'"), ("network tickets that are no longer open", FINISHED, NETWORK),
    ("active critical tickets", OPEN, "priority = 'P1 - Critical'"),
    ("solved cloud ops tickets", FINISHED, CLOUD_OPS), ("closed tickets for customer ops", CLOSED, "assigned_team = 'Customer Operations'"),
    ("open dba tickets", OPEN, "assigned_team = 'DBA Operations'"), ("backlog of the infrastructure team", OPEN, "assigned_team = 'Infrastructure Team'"),
    ("open cloud infrastructure tickets", OPEN, CLOUD), ("solved secops tickets", FINISHED, "assigned_team = 'SecOps Team'"),
    ("active phone tickets", OPEN, "channel = 'Phone'"), ("closed live chat tickets", CLOSED, "channel = 'Live Chat'"), ("closed tickets by email", CLOSED, "channel = 'Email'"),
    ("open tickets for crestview financial", OPEN, CRESTVIEW), ("open crestview tickets", OPEN, CRESTVIEW), ("solved apex tickets", FINISHED, "client_account = 'Apex Logistics'"),
    ("how many open tickets does kenji have", OPEN, KENJI), ("kenji sato's backlog", OPEN, KENJI)])
def test_a_dropped_condition_is_never_shown(demo, monkeypatch, question, status, condition):  # noqa: F811
    dropped, good = count(status), count(f"{status} AND {condition}")
    assert truth(demo, dropped) != truth(demo, good)
    assert ask(monkeypatch, question, good) == (truth(demo, good), None, 1)
    assert ask(monkeypatch, question, dropped, good) == (truth(demo, good), None, 2)
    for second in (dropped, count(condition), "CANNOT_ANSWER"):
        assert refused(ask(monkeypatch, question, dropped, second))


def test_another_value_or_a_wider_filter_is_not_the_condition(demo, monkeypatch):  # noqa: F811
    for wrong in (BILLING, "category IN ('Network & Connectivity', 'Billing & Account')", "category != 'Network & Connectivity'", "category IS NOT NULL",
                  "ticket_id IN (SELECT ticket_id FROM tickets WHERE category LIKE '%network%')", f"({NETWORK} OR {P2})"):
        assert refused(ask(monkeypatch, "active network tickets", *[count(f"{OPEN} AND {wrong}")] * 2)), wrong


@pytest.mark.parametrize("where", ["category LIKE '%network%'", "LOWER(category) LIKE 'network%'", "category IN ('Network & Connectivity')"])
def test_other_right_ways_to_write_the_condition(demo, monkeypatch, where):  # noqa: F811
    assert ask(monkeypatch, "active network tickets", count(f"{OPEN} AND {where}")) == ([[1]], None, 1)


def test_every_named_condition_is_needed(demo, monkeypatch):  # noqa: F811
    question, good = "closed P3 network tickets for cloud ops by phone", ["priority = 'P3 - Medium'", NETWORK, CLOUD_OPS, "channel = 'Phone'"]
    full = count(" AND ".join([CLOSED, *good]))
    assert ask(monkeypatch, question, full)[1] is None
    for left_out in good:
        part = count(" AND ".join([CLOSED, *(g for g in good if g != left_out)]))
        assert refused(ask(monkeypatch, question, part, part)) and ask(monkeypatch, question, part, full)[1] is None


def test_the_second_try_may_not_lose_the_month_or_the_status(demo, monkeypatch):  # noqa: F811
    first = count(f"{FINISHED} AND {OCTOBER}")
    question = "solved network tickets in october"
    assert ask(monkeypatch, question, first, count(f"{FINISHED} AND {OCTOBER} AND {NETWORK}"))[1] is None
    for bad in (f"{FINISHED} AND {NETWORK}", f"{OCTOBER} AND {NETWORK}", f"{FINISHED} AND {OCTOBER} AND {NETWORK} AND {P2}"):
        assert refused(ask(monkeypatch, question, first, count(bad)))


def test_status_and_condition_can_both_be_wrong(demo, monkeypatch):  # noqa: F811
    assert ask(monkeypatch, "active network tickets", count("status != 'Closed'"), count(f"{OPEN} AND {NETWORK}")) == ([[1]], None, 2)


# ---------- Two values, left-out values, groups and percentages ----------

@pytest.mark.parametrize("question,good,bad", [
    ("closed P1 and P2 tickets", f"{CLOSED} AND priority IN ('P1 - Critical', 'P2 - High')", f"{CLOSED} AND {P2}"),
    ("closed network or billing tickets", f"{CLOSED} AND ({NETWORK} OR {BILLING})", f"{CLOSED} AND {NETWORK}"),
    ("open tickets except network", f"{OPEN} AND category != 'Network & Connectivity'", OPEN),
    ("closed tickets excluding P2", f"{CLOSED} AND priority <> 'P2 - High'", f"{CLOSED} AND {P2}"),
    ("open non-network tickets", f"{OPEN} AND category != 'Network & Connectivity'", f"{OPEN} AND {NETWORK}"),
    ("tickets not closed yet for network", f"{OPEN} AND {NETWORK}", f"{OPEN} AND category != 'Network & Connectivity'"),
    ("tickets no longer open for network", f"{FINISHED} AND {NETWORK}", f"{FINISHED} AND category != 'Network & Connectivity'"),
    ("open tickets that are not network", f"{OPEN} AND category NOT LIKE '%network%'", f"{OPEN} AND {NETWORK}")])
def test_two_values_and_left_out_values(demo, monkeypatch, question, good, bad):  # noqa: F811
    assert ask(monkeypatch, question, count(good)) == (truth(demo, count(good)), None, 1)
    assert refused(ask(monkeypatch, question, count(bad), count(bad)))


def test_an_unclear_no_needs_the_condition_but_not_one_way(demo, monkeypatch):  # noqa: F811
    question = "closed tickets with no reply for network"
    for sign in ("=", "!="):
        assert ask(monkeypatch, question, count(f"{CLOSED} AND category {sign} 'Network & Connectivity'"))[1] is None
    assert refused(ask(monkeypatch, question, count(CLOSED), count(CLOSED)))


@pytest.mark.parametrize("question,hint", [
    ("open tickets except network", "category != 'Network & Connectivity'"), ("open tickets except crestview", "client_account NOT LIKE '%crestview%'"),
    ("open tickets for crestview", "client_account LIKE '%crestview%'")])
def test_the_hint_for_the_second_try(demo, monkeypatch, question, hint):  # noqa: F811
    chat = Replies(monkeypatch, count(OPEN), count(f"{OPEN} AND {hint}"))
    assert ask_data.answer_question(question)[2] is None and f"add the filter {hint}." in chat.notes(1)


def test_only_the_missing_word_is_named(demo, monkeypatch):  # noqa: F811
    first = count(f"{CLOSED} AND priority IN ('P1 - Critical', 'P2 - High')")
    text = str(ask(monkeypatch, "closed P1 and P2 network tickets", first, first)[1])
    assert "'network'" in text and "'p1'" not in text


GROUPS = "SELECT {0}, COUNT(*) AS count FROM tickets WHERE {1} GROUP BY {0} ORDER BY count DESC LIMIT {2}"


def test_the_condition_may_be_in_group_by(demo, monkeypatch):  # noqa: F811
    question = "closed tickets for cloud ops against the other teams"
    for sql in (GROUPS.format("assigned_team", CLOSED, 100), GROUPS.format("assigned_team", CLOSED, 100).replace("GROUP BY assigned_team", "GROUP BY 1")):
        assert ask(monkeypatch, question, sql) == (truth(demo, sql), None, 1)
    for wrong in (GROUPS.format("assigned_team", f"{CLOSED} AND assigned_team != 'Cloud Ops'", 100), GROUPS.format("channel", CLOSED, 100), GROUPS.format("assigned_team", CLOSED, 1)):  # another group, or only the top team
        assert refused(ask(monkeypatch, question, wrong, wrong))


@pytest.mark.parametrize("question,sql,right", [
    ("what percentage of network tickets are open", f"{SHARE.format(OPEN)} WHERE {NETWORK}", True), ("what percentage of network tickets are open", SHARE.format(OPEN), False),
    ("what % of open tickets are P2", f"{SHARE.format(P2)} WHERE {OPEN}", True), ("what % of open tickets are P2", f"{SHARE.format(BILLING)} WHERE {OPEN}", False)])
def test_percentages(demo, monkeypatch, question, sql, right):  # noqa: F811
    result = ask(monkeypatch, question, sql, sql) if not right else ask(monkeypatch, question, sql)
    assert refused(result) if not right else result == (truth(demo, sql), None, 1)


# ---------- A word that fits two columns ----------

@pytest.mark.parametrize("word,team,category", [
    ("cloud", CLOUD_OPS, CLOUD), ("infrastructure", "assigned_team = 'Infrastructure Team'", CLOUD), ("infra", "assigned_team = 'Infrastructure Team'", CLOUD)])
def test_either_column_is_fine_but_not_none_or_both(demo, monkeypatch, word, team, category):  # noqa: F811
    question = f"closed {word} tickets"
    for one in (team, category):
        assert ask(monkeypatch, question, count(f"{CLOSED} AND {one}"))[2] == 1
        assert ask(monkeypatch, question, count(CLOSED), count(f"{CLOSED} AND {one}"))[1] is None
    both = count(f"{CLOSED} AND {team} AND {category}")
    for bad in (count(CLOSED), both):
        assert refused(ask(monkeypatch, question, bad, bad))
    assert ask(monkeypatch, question, both, count(f"{CLOSED} AND {team}"))[1] is None
    grouped = GROUPS.format("assigned_team", CLOSED, 100)  # per team, but was the category dropped? Not sure, so no
    assert refused(ask(monkeypatch, f"{question} per team", grouped, grouped))
    assert ask(monkeypatch, f"{question} per team", GROUPS.format("assigned_team", f"{CLOSED} AND {category}", 100))[1] is None


@pytest.mark.parametrize("name,other", [("cloud ops", CLOUD), ("cloud operations", CLOUD), ("cloud infrastructure", CLOUD_OPS), ("infrastructure team", CLOUD)])
def test_a_full_name_fits_one_column_only(demo, monkeypatch, name, other):  # noqa: F811
    assert refused(ask(monkeypatch, f"closed {name} tickets", *[count(f"{CLOSED} AND {other}")] * 2))


# ---------- Words that name nothing ----------

@pytest.mark.parametrize("question", [
    "how many open support tickets", "open operations tickets", "open customer tickets", "open service tickets", "open tickets per account",
    "how many open tickets does the team have", "open tickets with low csat", "open tickets with high csat", "open sla compliance tickets",
    "who has access to open tickets", "open tickets per priority and channel", "which client has the most open tickets", "open networking tickets",
    "open tickets with an alert", "are there live open tickets", "will you show the open tickets", "open financial tickets", "open health tickets"])
def test_general_words_are_ignored(demo, monkeypatch, question):  # noqa: F811
    assert ask(monkeypatch, question, count(OPEN)) == ([[6]], None, 1)


@pytest.mark.parametrize("question", ["how many network tickets", "P2 tickets for cloud ops", "average time to resolve closed network tickets", "tickets for crestview financial"])
def test_without_a_status_meaning_nothing_is_checked(demo, monkeypatch, question):  # noqa: F811
    sql = "SELECT COUNT(*) AS count FROM tickets"
    assert ask(monkeypatch, question, sql) == ([[300]], None, 1)


def test_a_client_called_like_an_ordinary_word_does_not_block_open_tickets(demo, monkeypatch, tmp_path):  # noqa: F811
    db = tmp_path / "names.db"
    with sqlite3.connect(demo) as old, sqlite3.connect(db) as new:
        old.backup(new)
        for n, name in enumerate(("Open Bank", "Tickets Ltd", "Active Foods", "Will Media", "Sato Foods")):
            new.execute("UPDATE tickets SET client_account = ? WHERE ticket_id = (SELECT ticket_id FROM tickets WHERE status = 'Closed' ORDER BY 1 LIMIT 1 OFFSET ?)", (name, n))
    old.close()
    new.close()
    monkeypatch.setattr(ask_data, "DB", str(db))
    assert ask(monkeypatch, "how many open tickets", count(OPEN))[0] == [[6]]
    assert ask(monkeypatch, "will you show the active tickets", count(OPEN))[0] == [[6]]
    for one in (KENJI, "client_account = 'Sato Foods'"):  # an agent and a client: either is fine
        assert ask(monkeypatch, "closed sato tickets", count(f"{CLOSED} AND {one}"))[2] == 1


# ---------- The second prompt, the message and saved answers ----------

def test_the_second_try_names_the_condition(demo, monkeypatch):  # noqa: F811
    chat = Replies(monkeypatch, count(OPEN), count(f"{OPEN} AND {NETWORK}"))
    assert ask_data.answer_question("active network tickets")[2] is None
    assert "'network'" in chat.notes(1) and "category = 'Network & Connectivity'" in chat.notes(1)


def test_a_stored_name_the_user_did_not_type_stays_out_of_the_prompt(demo, monkeypatch):  # noqa: F811
    for question, good in (("open crestview tickets", CRESTVIEW), ("open tickets of kenji", KENJI)):
        chat = Replies(monkeypatch, count(OPEN), count(f"{OPEN} AND {good}"))
        assert ask_data.answer_question(question)[2] is None and len(chat.prompts) == 2
        assert not any("Crestview Financial" in p or "Kenji Sato" in p for p in chat.prompts)


def test_the_refusal_names_the_word_and_says_how_to_ask(demo, monkeypatch):  # noqa: F811
    text = str(ask(monkeypatch, "active network tickets", *[count(OPEN)] * 2)[1])
    assert "'network'" in text and re.match(r"I can't answer that: .+\. (Ask|Say) .*'.+'", text)


def test_a_saved_wrong_answer_is_caught(cache, demo, monkeypatch):  # noqa: F811
    q = "active network tickets"
    prompt = ask_data._sql_prompt(q, ask_data.get_schema(), ask_data._question_note(q)[0])
    ask_data.llm_cache.save("text_to_sql", ask_data.OLLAMA_MODEL, ask_data.SQL_OPTIONS, prompt, count(OPEN))
    assert saved_count() == 1 and refused(ask(monkeypatch, q, count(OPEN))) and saved_count() == 0
