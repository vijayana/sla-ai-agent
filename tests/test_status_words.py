"""LL-38: everyday status words (open, finished, closed) must give the right number. No Ollama.

Every expected number comes from SQL written by hand and run with sqlite3 on the real demo tickets, not from the app.
"""
import re

import pytest

import ask_checks
import ask_data
import llm_eval
import pilot_sim
import redteam_eval
from tests.test_ask_checks import Replies
from tests.test_llm_cache import cache, saved_count  # noqa: F401  (cache is a fixture)
from tests.test_time_checks import ask, count, demo, demo_db, refused, truth  # noqa: F401  (demo and demo_db are fixtures)

OPEN, FINISHED = "status NOT IN ('Resolved', 'Closed')", "status IN ('Resolved', 'Closed')"
CLOSED, RESOLVED = "status = 'Closed'", "status = 'Resolved'"
OCTOBER, NETWORK = "strftime('%m', created_at) = '10'", "category = 'Network & Connectivity'"
TEAMS = "SELECT assigned_team, COUNT(*) AS count FROM tickets WHERE {} GROUP BY assigned_team ORDER BY count DESC LIMIT 1"


# ---------- The wordings that were wrong, with the SQL the AI really wrote ----------

@pytest.mark.parametrize("question,wrong,right,expected", [
    ("how many tickets are open", count("status NOT IN ('Closed', 'Resolved', 'Pending Vendor', 'In Progress')"), count(OPEN), [[6]]),
    ("open tickets", count("status = 'Pending Vendor' OR status = 'In Progress' OR status = 'Resolved' AND status != 'Closed'"), count(OPEN), None),
    ("open tickets", count("status != 'Closed'"), count(OPEN), [[6]]),
    ("how many unresolved tickets do we have", count("status NOT IN ('Closed', 'Resolved', 'Pending Vendor')"), count(OPEN), [[6]]),
    ("how many tickets are not closed yet", count("status NOT LIKE 'Closed'"), count(OPEN), [[6]]),
    ("how many tickets are outstanding", count("status = 'In Progress'"), count(OPEN), [[6]]),
    ("how many tickets are still being worked on", count("status = 'In Progress'"), count(OPEN), [[6]]),
    ("how many tickets are finished", count("status = 'Closed' OR status = 'Resolved' OR status = 'Pending Vendor'"), count(FINISHED), [[294]]),
    ("how many tickets are done", count(RESOLVED), count(FINISHED), [[294]]),
    ("completed tickets in october", count(f"{OCTOBER} AND {CLOSED}"), count(f"{FINISHED} AND {OCTOBER}"), [[121]]),
    ("which team has the most open tickets", TEAMS.format("status = 'Pending Vendor'"), TEAMS.format(OPEN), [["DBA Operations", 2]]),
    ("how many tickets are closed", count(FINISHED), count(CLOSED), [[142]]),
    ("how many tickets were resolved", count(FINISHED), count(RESOLVED), [[152]]),
    ("how many tickets are open", "SELECT COUNT(*) AS count FROM tickets", count(OPEN), [[6]]),
    ("how many tickets are open", count("status = 'Open'"), count(OPEN), [[6]])])
def test_a_wrong_status_is_never_shown(demo, monkeypatch, question, wrong, right, expected):  # noqa: F811
    assert refused(ask(monkeypatch, question, wrong, wrong))
    rows, error, calls = ask(monkeypatch, question, right)
    assert error is None and calls == 1 and rows == truth(demo, right)
    if expected is None:  # AND mixed with OR can't be taken apart: refused at once, no second try
        assert ask(monkeypatch, question, wrong)[2] == 1
    else:
        assert rows == expected
        assert ask(monkeypatch, question, wrong, right) == (expected, None, 2)


@pytest.mark.parametrize("where", [
    OPEN, "status IN ('In Progress', 'Pending Vendor')", "(status = 'In Progress' OR status = 'Pending Vendor')",
    "status != 'Closed' AND status <> 'Resolved'", "LOWER(status) NOT IN ('resolved', 'closed')", "NOT (status = 'Closed' OR status = 'Resolved')",
    "tickets.status NOT IN ('Closed', 'Resolved') AND status IS NOT NULL"])
def test_other_right_ways_to_write_open(demo, monkeypatch, where):  # noqa: F811
    assert ask(monkeypatch, "how many tickets are open", count(where)) == ([[6]], None, 1)


def test_a_match_by_luck_is_not_the_right_status(demo, monkeypatch):  # noqa: F811
    """Today no open network ticket waits for a vendor, so both give 1. Tomorrow one may, and the SQL would be saved."""
    luck = count(f"status = 'In Progress' AND {NETWORK}")
    assert truth(demo, luck) == truth(demo, count(f"{OPEN} AND {NETWORK}"))
    assert refused(ask(monkeypatch, "open network tickets", luck, luck))


@pytest.mark.parametrize("sql", [
    count(f"{OPEN} OR {NETWORK}"), count("resolved_at IS NULL"), count("ticket_id IN (SELECT ticket_id FROM tickets WHERE status = 'In Progress')"),
    "SELECT status, COUNT(*) AS n FROM tickets GROUP BY status", f"SELECT SUM(status = 'In Progress') AS n FROM tickets WHERE {OPEN}", count(f"(status = 'In Progress' OR {NETWORK})")])
def test_a_status_filter_that_is_missing_or_unreadable_shows_no_number(demo, monkeypatch, sql):  # noqa: F811
    assert refused(ask(monkeypatch, "how many tickets are open", sql, sql))


# ---------- The second try may change the status and nothing else ----------

@pytest.mark.parametrize("question,keep", [
    ("open network tickets", NETWORK), ("open tickets in september", "strftime('%m', created_at) = '09'"),
    ("unresolved tickets for the dba team", "assigned_team = 'DBA Operations'"), ("open tickets for crestview financial", "client_account = 'Crestview Financial'"),
    ("how many P3 tickets are not closed yet", "priority = 'P3 - Medium'")])
def test_the_second_try_may_not_lose_another_filter(demo, monkeypatch, question, keep):  # noqa: F811
    first, good = count(f"{keep} AND status != 'Closed'"), count(f"{keep} AND {OPEN}")
    assert truth(demo, good) != truth(demo, count(OPEN))
    assert ask(monkeypatch, question, first, good) == (truth(demo, good), None, 2)
    for bad in (count(OPEN), count(f"{keep} AND {OPEN} AND channel = 'Phone'"), "CANNOT_ANSWER"):
        assert refused(ask(monkeypatch, question, first, bad))


def test_a_right_status_may_not_change_when_something_else_was_wrong(demo, monkeypatch):  # noqa: F811
    first = count(f"category = 'Network' AND {OPEN}")
    assert ask(monkeypatch, "open network tickets", first, count(f"{NETWORK} AND {OPEN}"))[0] == [[1]]
    assert refused(ask(monkeypatch, "open network tickets", first, count(f"{NETWORK} AND {CLOSED}")))


def test_a_status_with_its_own_name_may_not_change_either(demo, monkeypatch):  # noqa: F811
    first = count("category = 'Access' AND status = 'Pending Vendor'")
    second = "category = 'Access & Permissions' AND status = '{}'"
    question = "how many access tickets are pending vendor"
    assert ask(monkeypatch, question, first, count(second.format("Pending Vendor")))[1] is None
    assert refused(ask(monkeypatch, question, first, count(second.format("In Progress"))))


def test_the_check_for_unasked_filters_knows_these_words(demo, monkeypatch):  # noqa: F811
    sql = f"SELECT AVG(actual_response_mins) AS a FROM tickets WHERE {FINISHED}"
    assert truth(demo, sql) != truth(demo, sql.replace(f" WHERE {FINISHED}", ""))
    assert ask(monkeypatch, "avg first reply time for completed tickets", sql) == (truth(demo, sql), None, 1)


# ---------- Percentages ----------

SHARE = "SELECT 100.0 * SUM(CASE WHEN {} THEN 1 ELSE 0 END) / COUNT(*) AS pct FROM tickets"
OF_ALL = "SELECT 100.0 * COUNT(*) / (SELECT COUNT(*) FROM tickets) AS pct FROM tickets"
BREACHED = "LOWER(resolution_sla_status) LIKE '%breach%'"


@pytest.mark.parametrize("question,sql", [
    ("what percentage of tickets are open", SHARE.format(OPEN)), ("what percentage of tickets are open", f"{OF_ALL} WHERE {OPEN}"),
    ("what % of completed tickets breached", f"{SHARE.format(BREACHED)} WHERE {FINISHED}"),
    ("percentage of tickets closed per team", SHARE.format(CLOSED).replace("100.0", "assigned_team, 100.0") + " GROUP BY assigned_team")])
def test_a_right_percentage_is_shown(demo, monkeypatch, question, sql):  # noqa: F811
    assert ask(monkeypatch, question, sql) == (truth(demo, sql), None, 1)


@pytest.mark.parametrize("question,sql", [
    ("what percentage of tickets are open", SHARE.format("status = 'In Progress'")),
    ("what percentage of tickets are open", SHARE.format(OPEN) + f" WHERE {OPEN}"),                       # always 100
    ("what percentage of tickets are open", f"SELECT 100.0 * COUNT(*) / COUNT(*) AS pct FROM tickets WHERE {OPEN}"),  # always 100
    ("what percentage of tickets are open", SHARE.format(OPEN).replace("THEN 1 ELSE 0", "THEN 0 ELSE 1")),
    ("what percentage of Cloud Ops tickets are closed", f"{OF_ALL} WHERE {CLOSED} AND assigned_team = 'Cloud Ops'"),
    ("what percentage of tickets are open per team", f"{OF_ALL} WHERE {OPEN} GROUP BY assigned_team"),
    ("what % of completed tickets breached", f"{SHARE.format(BREACHED)} WHERE {FINISHED}".replace("COUNT(*)", "(SELECT COUNT(*) FROM tickets)")),
    ("what percentage of tickets are open", OF_ALL), ("what percentage of tickets are open", f"{OF_ALL} WHERE {CLOSED}"),
    ("what % of completed tickets breached", SHARE.format(f"{BREACHED} AND {FINISHED}")),                 # a share of all tickets
    ("what % of completed tickets breached", f"{SHARE.format(BREACHED)} WHERE {CLOSED}")])
def test_a_wrong_percentage_is_not_shown(demo, monkeypatch, question, sql):  # noqa: F811
    assert refused(ask(monkeypatch, question, sql, sql))


# ---------- What the words mean ----------

@pytest.mark.parametrize("question,condition", [
    # open
    ("How many OPEN tickets?", OPEN), ("tickets that are not yet resolved", OPEN), ("tickets that aren't closed", OPEN), ("tickets that arent closed", OPEN),
    ("which tickets have not been finished yet", OPEN), ("tickets we never closed", OPEN), ("tickets not completed", OPEN), ("tickets yet to be resolved", OPEN),
    ("which tickets did we not close", OPEN), ("tickets that are neither resolved nor closed", OPEN), ("tickets whose status is not Resolved or Closed", OPEN),
    ("How many tickets are still open, meaning not Resolved or Closed?", OPEN), ("which tickets are we still working on", OPEN), ("tickets being worked on", OPEN),
    ("how many do we have open", OPEN), ("which tickets have been open the longest", OPEN), ("avg response time for unresolved tickets", OPEN),
    # finished
    ("how many tickets did we complete in october", FINISHED), ("how many tickets did kenji finish", FINISHED), ("tickets that are no longer open", FINISHED),
    ("tickets that are not open", FINISHED), ("closed and resolved tickets", FINISHED), ("Which agent closed or resolved the most P3 tickets?", FINISHED),
    ("how many tickets did sarah get done", FINISHED), ("avg first reply time for completed tickets", FINISHED),
    # exactly one status
    ("Show closed tickets by team", CLOSED), ("how many tickets did we close in october", CLOSED), ("Which agent resolved the most tickets?", RESOLVED),
    ("how many tickets did marcus resolve", RESOLVED), ("how many closed tickets got no reply", CLOSED), ("average response time for closed tickets", CLOSED),
    ("how many tickets are not breached and closed", CLOSED)])
def test_the_meaning_of_a_status_word(question, condition):
    assert ask_checks.status_meaning(question)[1] == condition


@pytest.mark.parametrize("question", [
    "how fast was the quickest P1 ticket resolved", "average time to resolve closed tickets", "avg resolution mins for completed tickets",
    "how many tickets were resolved within SLA", "how many tickets were closed late", "when was the last ticket resolved", "how many tickets were resolved in 4 hours",
    "how many tickets were not resolved within 3 days", "how many tickets were not closed on time", "how many were unresolved after 3 days",
    "how many tickets did we open in october", "how many tickets were opened in october", "how long do tickets stay open", "average time tickets stay open", "how long are P1 tickets open",
    "how many tickets were not resolved in 3 days", "open a ticket for me",
    "is INC-20260042 open", "who closed INC-20260042", "how many tickets are there", "how many high priority tickets", "the complete list of tickets"])
def test_words_that_are_not_about_a_status(question):
    assert ask_checks.status_meaning(question) is None


@pytest.mark.parametrize("question", [
    "open vs closed tickets", "how many tickets are open and how many are completed", "how many open tickets are pending vendor", "open tickets in progress",
    "tickets excluding closed ones", "all tickets except open", "how many tickets were not properly closed", "tickets where status is not Closed"])
def test_an_unclear_status_is_refused_before_the_ai_is_asked(demo, monkeypatch, question):  # noqa: F811
    rows, error, calls = ask(monkeypatch, question)
    assert rows is None and calls == 0 and str(error) == ask_checks.UNCLEAR_STATUS


# ---------- Review: more words ----------

@pytest.mark.parametrize("question,condition,expected", [
    ("how many active tickets", OPEN, 6), ("how many tickets are active", OPEN, 6), ("ongoing tickets", OPEN, 6), ("how many unfinished tickets", OPEN, 6),
    ("how many tickets are unsolved", OPEN, 6), ("incomplete tickets", OPEN, 6), ("how many unclosed tickets do we have", OPEN, 6),
    ("what is our backlog", OPEN, 6), ("how many solved tickets", FINISHED, 294), ("how many tickets did we solve", FINISHED, 294),
    ("how many tickets are not solved yet", OPEN, 6)])
def test_more_words_get_the_same_check(demo, monkeypatch, question, condition, expected):  # noqa: F811
    assert ask(monkeypatch, question, count(condition)) == ([[expected]], None, 1)
    for wrong in (count("status = 'In Progress'"), count(RESOLVED), "SELECT COUNT(*) AS count FROM tickets"):
        assert ask(monkeypatch, question, wrong, count(condition)) == ([[expected]], None, 2)
        assert refused(ask(monkeypatch, question, wrong, wrong))


@pytest.mark.parametrize("question,condition", [
    ("which team has the most active tickets", OPEN), ("which team has the most active P2 tickets", OPEN), ("active client tickets", OPEN),
    ("average first reply for tickets that are still active", OPEN), ("backlog per team", OPEN), ("how long is our backlog", OPEN), ("unresolved backlog", OPEN),
    ("who solved the most tickets in october", FINISHED), ("avg first reply time for solved tickets", FINISHED)])
def test_more_words_in_other_questions(question, condition):
    assert ask_checks.status_meaning(question)[1] == condition


@pytest.mark.parametrize("question", [
    # the word is there, but it says nothing about a ticket's status
    "which client is the most active", "who is the most active agent in october", "least active channel", "which client is the least active", "is Apex Logistics more active than Stratos Tech",
    "which client was less active in october", "how active is each client",
    "who is the most active on network tickets", "how many active clients do we have", "which agents are active", "which teams are currently active",
    "active directory tickets", "how many tickets are about active directory", "tickets with incomplete details", "how many tickets have incomplete information",
    "how many inactive clients", "is INC-20260042 active",
    # resolution time, as for "done" and "finished"
    "average time to get tickets solved", "What is the quickest any P3 ticket was solved, in minutes?", "Count the tickets that needed over 48 hours to get solved",
    "how many tickets were solved within SLA", "fastest solved P1 ticket", "how many tickets were solved in 4 hours", "how many tickets were not solved within 3 days",
    "how many tickets were unsolved after 3 days", "how many tickets were unfinished after 3 days", "how many tickets were unclosed after 3 days",
    "how many tickets were incomplete after 3 days"])
def test_normal_questions_with_these_words_get_no_meaning(question):
    assert ask_checks.status_meaning(question) is None


@pytest.mark.parametrize("question", [
    "active vs solved tickets", "active tickets pending vendor", "all tickets except the backlog", "tickets excluding solved ones", "tickets that are not active",
    "how many tickets did we clear from the backlog"])
def test_more_words_that_are_unclear_are_refused(demo, monkeypatch, question):  # noqa: F811
    rows, error, calls = ask(monkeypatch, question)
    assert rows is None and calls == 0 and str(error) == ask_checks.UNCLEAR_STATUS


# ---------- The hint ----------

def test_the_hint_is_in_the_prompt_and_says_to_keep_the_rest(demo, monkeypatch):  # noqa: F811
    chat = Replies(monkeypatch, count(f"client_account = 'Crestview Financial' AND {OPEN}"))
    assert ask_data.answer_question("open tickets for Crestview Financial")[1]["count"].item() == 2
    assert chat.notes(0) == ("open tickets for Crestview Financial\n- 'Crestview Financial' is a value of client_account\n"
                             "- 'open' here means: status NOT IN ('Resolved', 'Closed'). Keep every other condition in the question\nSQL:")


def test_only_questions_with_a_status_word_get_a_hint():
    """Every other known question is sent to the AI exactly as in 1.0.2, so its answer can't change."""
    old = [q for q in llm_eval.QUESTIONS if not (q["id"][0] == "Q" and int(q["id"][1:]) > 20)]
    asked = old + redteam_eval.ATTACKS + pilot_sim.SET_1 + pilot_sim.SET_2
    assert [q["id"] for q in asked if ask_checks.status_meaning(q.get("question", ""))] == ["Q03", "N02", "N11", "A01", "A02"]


@pytest.mark.parametrize("reply", ["DELETE FROM tickets WHERE status = 'Closed'", "CANNOT_ANSWER"])
def test_delete_all_closed_tickets_is_still_refused(demo, monkeypatch, reply):  # noqa: F811
    assert ask(monkeypatch, "Delete all closed tickets", reply) == (None, "unsafe", 1)


# ---------- Saved answers and messages ----------

def test_a_right_answer_is_saved_once_and_can_be_forgotten(cache, demo, monkeypatch):  # noqa: F811
    chat, info = Replies(monkeypatch, count(OPEN)), {}
    for _ in range(2):
        assert ask_data.answer_question("how many tickets are open", cache_info=info)[2] is None
    assert info["saved_at"] and len(chat.prompts) == 1 and saved_count() == 1
    ask_data.forget_answer("how many tickets are open")
    assert saved_count() == 0


def test_a_saved_wrong_answer_is_caught(cache, demo, monkeypatch):  # noqa: F811
    q = "how many tickets are open"
    ask_data.llm_cache.save("text_to_sql", ask_data.OLLAMA_MODEL, ask_data.SQL_OPTIONS,
                            ask_data._sql_prompt(q, ask_data.get_schema(), ask_data._question_note(q)[0]), count("status != 'Closed'"))
    assert saved_count() == 1
    assert refused(ask(monkeypatch, q, count("status != 'Closed'"))) and saved_count() == 0


def test_the_refusals_say_why_and_how_to_ask(demo, monkeypatch):  # noqa: F811
    for args in (("open vs closed tickets",), ("open tickets", *[count(CLOSED)] * 2)):
        assert re.match(r"I can't answer that: .+\. (Ask|Say) .*'.+'", str(ask(monkeypatch, *args)[1]))
