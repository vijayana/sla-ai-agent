"""LL-40, number 19: no date range nobody asked for, and no lost first or last day. No Ollama.

122, 123, 66 and 4 come from SQL written by hand and run with sqlite3 on the demo tickets, not from the app.
"""
import shutil
import sqlite3

import pytest

import ask_checks
import ask_data
import llm_eval
import pilot_sim
from tests.test_ask_checks import Replies
from tests.test_llm_cache import cache, saved_count  # noqa: F401  (cache is a fixture)
from tests.test_status_words import NETWORK, OPEN
from tests.test_time_checks import ask, count, demo, demo_db, refused, truth  # noqa: F401  (demo and demo_db are fixtures)

HARDWARE = "category = 'Hardware & Endpoint'"
WHOLE_RANGE = "created_at BETWEEN '2026-09-01' AND '2026-11-30'"
# Made-up tickets on the days where the demo has none
MADE_UP = [("X1", "Hardware & Endpoint", "2026-11-30 15:00:00"), ("X2", "Network & Connectivity", "2026-11-30 15:00:00"),
           ("X3", "Hardware & Endpoint", "2026-11-01 00:00:00"), ("X4", "Hardware & Endpoint", "2026-09-30 23:30:00")]


@pytest.fixture
def more(demo_db, tmp_path, monkeypatch):  # noqa: F811
    path = str(shutil.copyfile(demo_db, tmp_path / "more.db"))
    with sqlite3.connect(path) as c:
        c.executemany("INSERT INTO tickets (ticket_id, category, created_at, status) VALUES (?, ?, ?, 'In Progress')", MADE_UP)
    c.close()
    monkeypatch.setattr(ask_data, "DB", path)
    return path


# ---------- The first and the last day of a range that was asked for ----------

OCTOBER = [
    "strftime('%m', created_at) = '10'",
    "strftime('%Y-%m', created_at) = '2026-10'",
    "created_at >= '2026-10-01' AND created_at < '2026-11-01'",
    "created_at >= '2026-10-01 00:00:00' AND created_at < '2026-11-01 00:00:00'",
    "created_at BETWEEN '2026-10-01' AND '2026-10-31'",
    "created_at BETWEEN '2026-10-01 00:00:00' AND '2026-10-31 00:00:00'",
    "created_at BETWEEN '2026-10-01' AND '2026-10-31 23:59:59'",
    "created_at BETWEEN '2026-10-01' AND '2026-11-01'",
    "created_at BETWEEN DATE('2026-10-01') AND DATE('2026-10-31')",
    "created_at >= '2026-10-01' AND created_at <= '2026-10-31'",
    "created_at >= '2026-10-01' AND created_at <= '2026-10-31 00:00:00'",
    "created_at >= '2026-10-01' AND created_at <= '2026-10-31 23:59:59'",
    "created_at >= '2026-10-01' AND created_at <= '2026-11-01'",
    "created_at > '2026-09-30' AND created_at < '2026-11-01'",
    "created_at > '2026-10-01' AND created_at < '2026-11-01'",
    "t.created_at BETWEEN '2026-10-01' AND '2026-10-31'",
]


@pytest.mark.parametrize("where", OCTOBER)
@pytest.mark.parametrize("question", ["tickets in October 2026", "how many tickets were created in october"])
def test_october_is_122_in_every_way_to_write_it(demo, monkeypatch, question, where):  # noqa: F811
    sql = count(where).replace("FROM tickets", "FROM tickets t") if "t." in where else count(where)
    assert ask(monkeypatch, question, sql) == ([[122]], None, 1)


@pytest.mark.parametrize("where", OCTOBER)
def test_tickets_on_the_edge_do_not_count_for_october(more, monkeypatch, where):
    """X3 is at 00:00 on 1 November, X4 late on 30 September."""
    sql = count(where).replace("FROM tickets", "FROM tickets t") if "t." in where else count(where)
    assert ask(monkeypatch, "tickets in October 2026", sql) == ([[122]], None, 1)


@pytest.mark.parametrize("question", [
    "how many tickets from 1 October to 1 November 2026", "tickets from october 1 to november 1", "tickets from oct 1st to nov 1st",
    "tickets from the 1st of october to the 1st of november", "tickets between 2026-10-01 and 2026-11-01", "tickets from 1/10 to 1/11"])
@pytest.mark.parametrize("where", ["created_at BETWEEN '2026-10-01' AND '2026-11-01'",
                                   "created_at >= '2026-10-01' AND created_at <= '2026-11-01'",
                                   "created_at > '2026-10-01' AND created_at <= '2026-11-01'"])
def test_a_last_day_that_is_named_counts(demo, monkeypatch, question, where):  # noqa: F811
    assert ask(monkeypatch, question, count(where)) == ([[123]], None, 1)


@pytest.mark.parametrize("question,where,expected", [
    ("tickets from 1 to 15 October 2026", "created_at BETWEEN '2026-10-01' AND '2026-10-15'", 66),
    ("tickets from 1 to 15 October 2026", "created_at >= '2026-10-01' AND created_at <= '2026-10-15'", 66),
    ("tickets from 1 to 15 October 2026", "created_at > '2026-10-01' AND created_at <= '2026-10-15'", 66),
    ("how many tickets were created on 15 October 2026", "created_at = '2026-10-15'", 4),
    ("how many tickets were created on 15 October 2026", "created_at == '2026-10-15 00:00:00'", 4)])
def test_days_inside_a_month(demo, monkeypatch, question, where, expected):  # noqa: F811
    assert ask(monkeypatch, question, count(where)) == ([[expected]], None, 1)


@pytest.mark.parametrize("question,where,right", [
    ("tickets after 1 October 2026", "created_at > '2026-10-01'", "created_at >= '2026-10-02'"),
    ("tickets after 15 October 2026", "created_at > '2026-10-15'", "created_at >= '2026-10-16'"),
    ("tickets after september", "created_at > '2026-09-30'", "created_at >= '2026-10-01'"),
    # Right today, so it must stay right: the AI wrote > for "from" and <= for "before"
    ("tickets from 15 October 2026", "created_at > '2026-10-15'", "created_at >= '2026-10-15'"),
    ("tickets of the last 3 days", "created_at > '2026-11-26'", "created_at >= '2026-11-26'"),
    ("tickets created in the past 3 days", "created_at > '2026-11-26'", "created_at >= '2026-11-26'"),
    ("tickets since 1 October 2026", "created_at > '2026-10-01'", "created_at >= '2026-10-01'"),
    ("tickets before 15 October 2026", "created_at <= '2026-10-15'", "created_at < '2026-10-15'"),
    ("tickets not from 1 to 15 October 2026", "created_at NOT BETWEEN '2026-10-01' AND '2026-10-15'",
     "created_at < '2026-10-01' OR created_at >= '2026-10-16'"),
    ("tickets resolved on 15 October 2026", "resolved_at = '2026-10-15'", "resolved_at >= '2026-10-15' AND resolved_at < '2026-10-16'")])
def test_after_from_and_before(demo, question, where, right):  # noqa: F811
    assert truth(demo, ask_checks.fix_dates(question, count(where))) == truth(demo, count(right)) != [[0]]


@pytest.mark.parametrize("where", OCTOBER[:4] + ["created_at <= '2026-11-31'", "created_at <= '2026-10-31 18:30:00'", "resolved_at IS NOT NULL",
                                                              "julianday(resolved_at) - julianday(created_at) > 3"])
def test_what_is_right_today_is_not_touched(where):
    assert ask_checks.fix_dates("tickets in October 2026", count(where)) == count(where)


@pytest.mark.parametrize("where", OCTOBER)
def test_a_corrected_sql_is_not_changed_again(where):
    for question in ("tickets in October 2026", "tickets from 1 October to 1 November 2026", "tickets after 1 October"):
        once = ask_checks.fix_dates(question, count(where))
        assert ask_checks.fix_dates(question, once) == once


def test_a_corrected_sql_is_saved_and_used_again(cache, demo, monkeypatch):  # noqa: F811
    question = "tickets from 1 October to 1 November 2026"
    Replies(monkeypatch, count("created_at BETWEEN '2026-10-01' AND '2026-11-01'"))
    for saved in (False, True):
        info = {}
        _, df, error = ask_data.answer_question(question, cache_info=info)
        assert error is None and df.values.tolist() == [[123]] and bool(info.get("saved_at")) is saved


# ---------- A date range nobody asked for ----------

# The SQL that Qwen wrote in the evals of 26 December
Q38 = ("SELECT COUNT(*) AS count FROM tickets WHERE status NOT IN ('Resolved', 'Closed') AND category IN ('Hardware & Endpoint') AND assigned_team IN "
       "('IAM Support', 'Infrastructure Team', 'Field Services') AND channel IN ('Phone', 'Live Chat', 'Email') AND " + WHOLE_RANGE)
Q39 = (f"SELECT COUNT(*) AS count FROM tickets WHERE status NOT IN ('Resolved', 'Closed') AND {WHOLE_RANGE} AND category IN "
       "('Network & Connectivity') AND response_sla_status LIKE '%breach%'")


@pytest.mark.parametrize("question,sql,right", [("active hardware tickets", Q38, f"{OPEN} AND {HARDWARE}"),
                                                ("network backlog", Q39, f"{OPEN} AND {NETWORK}")])
def test_the_real_sql_with_a_ticket_on_the_last_day(more, monkeypatch, question, sql, right):
    assert ask(monkeypatch, question, sql) == (truth(more, count(right)), None, 1)


def test_an_added_range_is_removed_even_if_it_only_loses_early_tickets(more, monkeypatch):
    sql = count(f"{HARDWARE} AND created_at >= '2026-10-01'")
    assert ask(monkeypatch, "how many hardware tickets", sql) == (truth(more, count(HARDWARE)), None, 1)


Q10 = ("SELECT assigned_team, AVG(csat_score_1_5) AS avg_csat_score{} FROM tickets {}GROUP BY assigned_team ORDER BY avg_csat_score ASC LIMIT 100")


@pytest.mark.parametrize("extra,month", [(", COUNT(*) AS count", "strftime('%m', created_at) = '09' AND strftime('%Y', created_at) = '2026'"),
                                         ("", "strftime('%m', created_at) = '10'")])
def test_q10_with_a_month_nobody_asked_for(demo, monkeypatch, extra, month):  # noqa: F811
    rows, error, calls = ask(monkeypatch, "Which team has the lowest average CSAT score?", Q10.format(extra, f"WHERE {month} "))
    assert (error, calls) == (None, 1) and rows == truth(demo, Q10.format(extra, ""))
    assert rows[0][0] == "IAM Support" and round(rows[0][1], 2) == 3.38  # with the September filter: 3.08


@pytest.mark.parametrize("question", [
    "What is the SLA compliance percentage?", "breach rate", "Top 5 clients with most breaches", "List the ticket IDs of all breached P1 tickets",
    "how many tickets took more than 3 days to resolve", "how many tickets are there in total", "tickets per month", "avg csat", "open tickets",
    "which month has most breaches", "Which agent closed or resolved the most P3 tickets?"])
def test_questions_without_a_date(demo, question):  # noqa: F811
    assert ask_checks.no_date_asked(question, ask_data._all_name_words())


ASKED = ["tickets in october", "tickets in may", "p1 tickets last week", "tickets since 5 nov", "tickets on 10/11", "tickets in week 40",
         "tickets this year", "tickets in 2026", "tickets in q3", "tickets in octber", "recent tickets", "tickets created today", "tickets on the 5th",
         "tickets of the last 3 days", "tickets created 3 days ago", "tickets raised on monday", "weekend tickets", "laptop tickets", "new tickets",
         "how many tickets in the first month", "tickets from the last 2 weeks", "tickets older than 3 days", "tickets last quarter"]


@pytest.mark.parametrize("question", ASKED)
def test_a_date_or_an_unknown_word_keeps_the_filter(demo, question):  # noqa: F811
    assert not ask_checks.no_date_asked(question, ask_data._all_name_words())
    sql = count("created_at >= '2026-10-05'")
    assert ask_data._unasked_filters(question, sql) == (set(), sql)


def test_a_misspelled_month_keeps_its_filter(demo, monkeypatch):  # noqa: F811
    assert ask(monkeypatch, "tickets in octber", count(OCTOBER[0])) == ([[122]], None, 1)


def test_a_condition_that_is_no_date_range_stays(demo, monkeypatch):  # noqa: F811
    """A length of time and "has an end" use the date columns too."""
    long = count("julianday(resolved_at) - julianday(created_at) > 3")
    assert ask(monkeypatch, "how many tickets took more than 3 days to resolve", long) == (truth(demo, long), None, 1)
    done = count("resolved_at IS NOT NULL")
    assert ask_data._unasked_filters("how many tickets", done) == (set(), done)


@pytest.mark.parametrize("where", [
    f"({NETWORK} OR created_at >= '2026-11-01')", f"(created_at >= '2026-11-01' OR {NETWORK})", f"{NETWORK} OR created_at >= '2026-11-01'",
    f"({NETWORK} AND created_at >= '2026-11-01')", "(csat_score_1_5 = 1 AND created_at >= '2026-11-01')",
    f"{NETWORK} AND (created_at >= '2026-11-01' OR resolved_at IS NULL)"])
def test_a_date_mixed_with_another_condition_is_refused(demo, monkeypatch, where):  # noqa: F811
    """Removing the whole part would also remove the category: 300 instead of 40."""
    rows, error, calls = ask(monkeypatch, "how many network tickets", count(where))
    assert (rows, str(error), calls) == (None, ask_checks.UNASKED_FILTER, 1)


@pytest.mark.parametrize("dates", ["(created_at < '2026-10-01' OR created_at >= '2026-11-01')", "(created_at < '2026-10-01' OR resolved_at >= '2026-11-01')"])
def test_two_dates_with_or_are_removed(demo, monkeypatch, dates):  # noqa: F811
    assert ask(monkeypatch, "how many network tickets", count(f"{NETWORK} AND {dates}")) == ([[40]], None, 1)


@pytest.mark.parametrize("extra,told", [("created_at >= '2026-11-01'", True), (WHOLE_RANGE, False)])
def test_a_second_try_may_drop_the_range(more, monkeypatch, extra, told):
    """Told to, if the range loses tickets. The whole range loses none, but dropping it is no reason to refuse."""
    good = count(f"{OPEN} AND {HARDWARE}")
    chat = Replies(monkeypatch, count(f"status != 'Closed' AND {HARDWARE} AND {extra}"), good)
    _, df, error = ask_data.answer_question("active hardware tickets")
    assert error is None and df.values.tolist() == truth(more, good) and ("every filter on created_at" in chat.notes(1)) is told


def test_a_second_try_may_not_drop_a_date_that_was_asked_for(more, monkeypatch):
    october, good = OCTOBER[0], f"{OPEN} AND {HARDWARE}"
    first = count(f"status != 'Closed' AND {HARDWARE} AND {october}")
    assert refused(ask(monkeypatch, "active hardware tickets in october", first, count(good)))
    assert ask(monkeypatch, "active hardware tickets in october", first, count(f"{good} AND {october}"))[1] is None


# ---------- The computer's clock ----------

@pytest.mark.parametrize("where", [
    "created_at >= date('now','-7 days')", "created_at >= DATE('NOW', '-7 days')", "created_at > CURRENT_DATE", "created_at > datetime()",
    "julianday('now') - julianday(created_at) < 7", "strftime('%W', created_at) = strftime('%W')"])
def test_the_computer_clock_is_refused(cache, demo, monkeypatch, where):  # noqa: F811
    result = ask(monkeypatch, "how many tickets were created last week", count(where))
    assert refused(result) and str(result[1]) == ask_checks.CLOCK and result[2] == 1 and saved_count() == 0


# ---------- The hint for a range of days ----------

HINT = "- A range of days: created_at >= the first day AND created_at < the day after the last day, each written as 'YYYY-MM-DD'\n"
Q40 = "how many tickets were created from 1 to 15 October 2026"


@pytest.mark.parametrize("days", ["1 to 15 October", "between 28 September and 3 October", "October 5 to October 10", "1st and 5th of November",
                                  "2026-10-01 to 2026-10-15", "between 10 and 20 October 2026", "October 5 to 10", "5-10 Oct",
                                  "between the 1st and the 5th of November", "from October 5, 2026 until October 10, 2026"])
def test_a_range_of_days_gets_the_hint(demo, days):  # noqa: F811
    assert ask_data._question_note(f"how many tickets {days}") == (HINT, None)


@pytest.mark.parametrize("question", ["tickets from October to November", "tickets on 15 October", "P1 to P3 tickets", "P1 to P3 in October 2026",
                                      "tickets from October 2026 to November 2026", "tickets that took 3 to 5 days in October", "tickets since 5 October",
                                      "tickets on the 1st and 5th of November", "tickets on 1 October and 5 October"])
def test_no_range_of_days_no_hint(question):
    """"On the 1st and 5th" is two days: the hint would also count the days between them."""
    assert not ask_checks.names_day_range(question)


def test_of_all_eval_and_pilot_questions_only_q40_and_q42_name_a_range_of_days():
    questions = [q["question"] for q in llm_eval.QUESTIONS + pilot_sim.SET_1 + pilot_sim.SET_2]
    assert len(questions) > 100 and [q for q in questions if ask_checks.names_day_range(q)] == [Q40, "how many tickets were resolved from 1 to 15 October 2026"]


def test_the_hint_keeps_the_notes_about_names_and_status(demo, monkeypatch):  # noqa: F811
    question = "open tickets for Crestview Financial from 1 to 15 October 2026"
    note, problem = ask_data._question_note(question)
    without, _ = ask_data._question_note("open tickets for Crestview Financial")
    assert problem is None and HINT in note and note.replace(HINT, "") == without
    assert "client_account" in without and "here means" in without


def test_q40_with_the_hint(demo, monkeypatch):  # noqa: F811
    chat = Replies(monkeypatch, count("created_at >= '2026-10-01' AND created_at < '2026-10-16'"))
    _, df, error = ask_data.answer_question(Q40)
    assert error is None and df.values.tolist() == [[66]] and HINT in chat.notes(0)
