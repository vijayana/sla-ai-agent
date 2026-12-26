"""LL-41: "from 1 to 15 October" is read by code, and code writes the date filter. No Ollama.

The right numbers were counted by hand-written SQL on the demo tickets, not by the app.
"""
import shutil
import sqlite3

import pytest

import ask_checks
import ask_data
from tests.test_ask_checks import Replies
from tests.test_llm_cache import cache, saved_count  # noqa: F401  (cache is a fixture)
from tests.test_time_checks import ask, count, demo, demo_db, refused, truth  # noqa: F401  (demo and demo_db are fixtures)

RESOLVED, CLOSED, FINISHED = "status = 'Resolved'", "status = 'Closed'", "status IN ('Resolved', 'Closed')"
P2, BREACHED = "priority = 'P2 - High'", "LOWER(resolution_sla_status) LIKE '%breach%'"
Q42 = "how many tickets were resolved from 1 to 15 October 2026"

# question, the other filter, column, first day, last day, the day after, right number
ASKED = [
    (Q42, RESOLVED, "resolved_at", "2026-10-01", "2026-10-15", "2026-10-16", 28),
    ("how many tickets were closed from 1 to 15 October 2026", CLOSED, "resolved_at", "2026-10-01", "2026-10-15", "2026-10-16", 35),
    ("how many tickets were finished from 1 to 15 October 2026", FINISHED, "resolved_at", "2026-10-01", "2026-10-15", "2026-10-16", 63),
    ("how many tickets were resolved from 1 to 15 November 2026", RESOLVED, "resolved_at", "2026-11-01", "2026-11-15", "2026-11-16", 21),
    ("how many tickets were created from 1 to 15 October 2026", "", "created_at", "2026-10-01", "2026-10-15", "2026-10-16", 66),
    ("how many tickets were created from 1 to 15 November 2026", "", "created_at", "2026-11-01", "2026-11-15", "2026-11-16", 45),
    ("how many tickets were created between 5 and 10 October 2026", "", "created_at", "2026-10-05", "2026-10-10", "2026-10-11", 27),
    ("how many tickets between 28 September and 3 October 2026", "", "created_at", "2026-09-28", "2026-10-03", "2026-10-04", 15),
    ("how many P2 tickets were created between 10 and 20 October 2026", P2, "created_at", "2026-10-10", "2026-10-20", "2026-10-21", 12),
    ("how many tickets created from 1 to 15 October 2026 breached", BREACHED, "created_at", "2026-10-01", "2026-10-15", "2026-10-16", 9),
]
WAYS = {
    "whole month": "{c} >= '{y}-01' AND {c} < '2026-12-01'",
    "month only": "strftime('%Y-%m', {c}) = '{y}'",
    "right": "{c} >= '{a}' AND {c} < '{n}'",
    "between, next day": "{c} BETWEEN '{a}' AND '{n}'",
    "between, last day": "{c} BETWEEN '{a}' AND '{b}'",
    "between, in brackets": "({c} BETWEEN '{a}' AND '{n}')",
    "<= next day": "{c} >= '{a}' AND {c} <= '{n}'",
    "to the last second": "{c} BETWEEN '{a} 00:00:00' AND '{b} 23:59:59'",
    "strftime": "strftime('%m', {c}) = '{m}' AND strftime('%d', {c}) BETWEEN '{d}' AND '{e}'",
    "strftime, cast": "strftime('%m', {c}) = '{m}' AND CAST(strftime('%d', {c}) AS INTEGER) BETWEEN 1 AND 15",
    "strftime, with year": "strftime('%Y', {c}) = '2026' AND strftime('%m', {c}) = '{m}' AND strftime('%d', {c}) <= '{e}'",
    "strftime, two columns": "strftime('%m', created_at) = '{m}' AND strftime('%d', resolved_at) BETWEEN '{d}' AND '{e}'",
    "one day": "{c} LIKE '{a}%'",
    "two days with OR": "({c} LIKE '{a}%' OR {c} LIKE '{b}%')",
    "wrong column": "{w} >= '{a}' AND {w} < '{n}'",
    "wrong column, between": "{w} BETWEEN '{a}' AND '{b}'",
    "computer's clock": "{c} >= date('now', '-15 days')",
    "another year": "{c} >= '2023-10-01' AND {c} < '2023-10-16'",
    "no date": "",
}


def written(way, column, first, last, after):
    wrong = "created_at" if column == "resolved_at" else "resolved_at"
    return WAYS[way].format(c=column, w=wrong, a=first, b=last, n=after, y=first[:7], m=first[5:7], d=first[8:], e=last[8:])


def select(*conditions):
    where = " AND ".join(c for c in conditions if c)
    return "SELECT COUNT(*) AS count FROM tickets" + (f" WHERE {where}" if where else "")


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("question,other,column,first,last,after,right", ASKED)
def test_right_in_every_way_to_write_it(demo, monkeypatch, question, other, column, first, last, after, right, way):  # noqa: F811
    dates = written(way, column, first, last, after)
    for sql in (select(other, dates), select(dates, other)):
        assert ask(monkeypatch, question, sql) == ([[right]], None, 1)


@pytest.mark.parametrize("question,sql,right", [
    # What the real AI wrote with version 1.2.0 on 26 December, when it showed 59, 37, 66 and 50
    (Q42, "SELECT COUNT(*) AS count FROM tickets WHERE status = 'Resolved' AND created_at >= '2026-10-01' AND created_at < '2026-11-01';", 28),
    (ASKED[1][0], "SELECT COUNT(*) AS count FROM tickets WHERE status = 'Closed' AND created_at >= '2026-10-01' AND created_at < '2026-10-16';", 35),
    (ASKED[2][0], "SELECT COUNT(*) AS count FROM tickets WHERE status IN ('Resolved', 'Closed') AND created_at >= '2026-10-01' AND created_at < '2026-10-16';", 63),
    (ASKED[3][0], "SELECT COUNT(*) AS count FROM tickets WHERE status = 'Resolved' AND created_at >= '2026-11-01' AND created_at < '2026-12-01';", 21),
    (Q42, "SELECT COUNT(*) AS count FROM tickets t WHERE t.status = 'Resolved' AND t.created_at >= '2026-10-01' LIMIT 100", 28)])
def test_the_sql_of_the_real_ai(demo, monkeypatch, question, sql, right):  # noqa: F811
    assert ask(monkeypatch, question, sql) == ([[right]], None, 1)


# ---------- Reading the question ----------

OCT = ("2026-10-01", "2026-10-15")


@pytest.mark.parametrize("question,column,days", [
    ("tickets from 1 to 15 October 2026", "created_at", OCT),
    ("tickets from 1 to 15 october", "created_at", OCT),  # the tickets hold October in one year only
    ("tickets from the 1st to the 15th of October, 2026", "created_at", OCT),
    ("tickets 1-15 Oct 2026", "created_at", OCT),
    ("tickets from October 1 to 15, 2026", "created_at", OCT),
    ("tickets from October 1 to October 15 of 2026", "created_at", OCT),
    ("tickets from October 1, 2026 until October 15, 2026", "created_at", OCT),
    ("tickets from 1 October 2026 to 15 October", "created_at", OCT),
    ("tickets from 2026-10-01 to 2026-10-15", "created_at", OCT),
    ("tickets between the 1st and the 15th of October", "created_at", OCT),
    ("tickets from 28 sept to 3 oct", "created_at", ("2026-09-28", "2026-10-03")),
    ("tickets from 1 October to 1 November 2026", "created_at", ("2026-10-01", "2026-11-01")),
    ("tickets from 5 to 5 October 2026", "created_at", ("2026-10-05", "2026-10-05")),
    ("which agent closed the most tickets from 1 to 15 October 2026", "resolved_at", OCT),
    ("how many tickets did Priya Nair resolve from 1 to 15 October 2026", "resolved_at", OCT),
    ("how many tickets were completed from 1 to 15 October 2026", "resolved_at", OCT),
    ("how many tickets got fixed from 1 to 15 October 2026", "resolved_at", OCT),
    ("how many tickets did Acme open from 1 to 15 October 2026", "created_at", OCT),
    ("unresolved tickets from 1 to 15 October 2026", "created_at", OCT),
    ("open tickets created from 1 to 15 October 2026", "created_at", OCT),
    ("tickets created from 1 to 15 October 2026 that are not closed", "created_at", OCT),
    ("average resolution time of tickets from 1 to 15 October 2026", "created_at", OCT),
    ("tickets from 1 to 15 October 2026 that took more than 3 days to resolve", "created_at", OCT),
    ("tickets per day from 1 to 15 October 2026", "created_at", OCT)])
def test_the_days_in_the_question(demo, question, column, days):  # noqa: F811
    assert ask_data._asked_days(question) == (column, *days)


@pytest.mark.parametrize("question", [
    "how many tickets in October 2026", "tickets on 15 October 2026", "tickets on the 1st and 5th of November", "open tickets",
    "first week of October 2026", "P1 to P3 in October 2026"])
def test_no_range_of_days(demo, question):  # noqa: F811
    assert ask_data._asked_days(question) is None


REFUSED = [
    # two ranges, or a range and another date
    "tickets from 1 to 15 October 2026 and from 1 to 15 November 2026", "tickets from 1 to 5 and 10 to 15 October 2026",
    "tickets from 1 to 15 October 2026 compared to November", "tickets from 1 to 15 October 2026 and 20 October 2026",
    "tickets from 1 to 15 October 2026 and 20", "tickets from 1 to 15 October 2026 and all of November", "tickets from 1 to 15 October 2026 vs the previous period",
    "tickets from 1 to 15 October in 2025 and 2026", "tickets from 1 to 15 October 2026 and last week",
    "tickets from 1 to 15 October 2026 on mondays", "weekend tickets from 1 to 15 October 2026", "tickets from 1 to 15 October 2026 after 9 am",
    "tickets from 1 to 15 October 2026 in the morning", "tickets from 1 to 15 October 26",
    # days that do not exist, or in the wrong order
    "tickets from 1 to 31 November 2026", "tickets from 0 to 5 October 2026", "tickets from 15 to 1 October 2026", "tickets from 2026-10-01 to 2026-13-05", "tickets from 2026-00-05 to 2026-10-10",
    "tickets from 2026-10-15 to 2026-10-01", "tickets from 28 December to 3 January 2027",
    # created and resolved
    "tickets created and resolved from 1 to 15 October 2026", "closed tickets that were raised from 1 to 15 October 2026",
    "how many tickets opened from 1 to 15 October 2026 are resolved", "how many resolved tickets did Acme open from 1 to 15 October 2026",
    # not those days, or open during those days
    "tickets not from 1 to 15 October 2026", "all tickets except from 1 to 15 October 2026", "tickets outside 1 to 15 October 2026",
    "tickets before 1 to 15 October 2026", "tickets not closed from 1 to 15 October 2026", "tickets that were open from 1 to 15 October 2026",
    # two days, or a range? And replies have a date of their own
    "tickets created 1 October and 5 October 2026", "how many tickets were answered from 1 to 15 October 2026",
    "tickets handled by Kenji Sato from 1 to 15 October 2026", "tickets reopened from 1 to 15 October 2026", "tickets due from 1 to 15 October 2026",
    # found after the first version of the fix
    "tickets from 1 to 15 October 2026 excluding the 5th", "tickets from 1 to 15 October 2026, only day 3", "tickets from 1 to 15 October 2026 at 9 o'clock",
    "tickets with csat 1 to 3 October 2026", "priority 1 to 3 October 2026", "tickets from 1 to 15 October every year",
    "tickets waiting for the vendor from 1 to 15 October 2026",
    # the tickets do not show the year
    "tickets from 1 to 5 March"]


@pytest.mark.parametrize("question", REFUSED)
def test_refused_before_the_ai_is_asked(demo, monkeypatch, question):  # noqa: F811
    result = ask(monkeypatch, question, select())
    assert refused(result) and result[2] == 0


@pytest.fixture
def two_years(demo_db, tmp_path, monkeypatch):  # noqa: F811
    path = str(shutil.copyfile(demo_db, tmp_path / "two.db"))
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO tickets (ticket_id, status, created_at, resolved_at) VALUES ('X1', 'Resolved', '2024-12-30 10:00:00', '2025-10-05 10:00:00')")
        c.execute("INSERT INTO tickets (ticket_id, status, created_at, resolved_at) VALUES ('X2', 'Resolved', '2025-01-02 10:00:00', '2025-10-06 10:00:00')")
    c.close()
    monkeypatch.setattr(ask_data, "DB", path)


def test_the_year_comes_from_the_column_that_is_asked_for(two_years, monkeypatch):
    assert ask_data._asked_days("tickets from 1 to 15 October") == ("created_at", *OCT)
    result = ask(monkeypatch, "tickets resolved from 1 to 15 October", select(RESOLVED))
    assert refused(result) and str(result[1]) == ask_checks.NO_YEAR.format("October") and result[2] == 0
    assert ask(monkeypatch, "tickets resolved from 1 to 15 October 2025", select(RESOLVED)) == ([[2]], None, 1)


def test_a_range_over_new_year(two_years):
    assert ask_data._asked_days("tickets from 30 December to 3 January") == ("created_at", "2024-12-30", "2025-01-03")


def test_a_client_with_a_word_such_as_closed_in_its_name(demo, tmp_path, monkeypatch):  # noqa: F811
    path = str(shutil.copyfile(demo, tmp_path / "names.db"))
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO tickets (ticket_id, client_account, created_at) VALUES ('X1', 'Closed Monday Ltd', '2026-10-05 10:00:00')")
    c.close()
    monkeypatch.setattr(ask_data, "DB", path)
    assert ask_data._asked_days("Closed Monday Ltd tickets from 1 to 15 October 2026") == ("created_at", *OCT)


# ---------- Changing the SQL ----------

DAYS = "DATE(created_at) BETWEEN '2026-10-01' AND '2026-10-15'"


@pytest.mark.parametrize("question,sql,right", [
    ("tickets per team from 1 to 15 October 2026",
     "SELECT assigned_team, COUNT(*) AS n FROM tickets WHERE created_at < '2026-11-01' GROUP BY assigned_team ORDER BY n DESC, assigned_team LIMIT 3",
     f"SELECT assigned_team, COUNT(*) AS n FROM tickets WHERE {DAYS} GROUP BY assigned_team ORDER BY n DESC, assigned_team LIMIT 3"),
    ("tickets per day from 1 to 15 October 2026",
     "SELECT DATE(created_at) AS day, COUNT(*) FROM tickets GROUP BY DATE(created_at) ORDER BY day",
     f"SELECT DATE(created_at), COUNT(*) FROM tickets WHERE {DAYS} GROUP BY 1 ORDER BY 1"),
    ("tickets from 1 to 15 October 2026 by email or phone",
     "SELECT COUNT(*) FROM tickets WHERE channel = 'Email' OR channel = 'Phone'",
     f"SELECT COUNT(*) FROM tickets WHERE (channel = 'Email' OR channel = 'Phone') AND {DAYS}"),
    ("tickets from 1 to 15 October 2026 that took more than 3 days to resolve",
     "SELECT COUNT(*) FROM tickets WHERE julianday(resolved_at) - julianday(created_at) > 3 AND created_at >= '2026-10-01'",
     f"SELECT COUNT(*) FROM tickets WHERE actual_resolution_mins > 4320 AND {DAYS}"),
    ("average resolution time per team for tickets from 1 to 15 October 2026",
     "SELECT assigned_team, AVG(julianday(resolved_at) - julianday(created_at)) FROM tickets GROUP BY assigned_team",
     f"SELECT assigned_team, AVG(julianday(resolved_at) - julianday(created_at)) FROM tickets WHERE {DAYS} GROUP BY assigned_team"),
    ("what percentage of tickets from 1 to 15 October 2026 breached",
     f"SELECT 100.0 * SUM(CASE WHEN {BREACHED} THEN 1 ELSE 0 END) / COUNT(*) FROM tickets WHERE strftime('%m', created_at) = '10'",
     f"SELECT 100.0 * SUM(CASE WHEN {BREACHED} THEN 1 ELSE 0 END) / COUNT(*) FROM tickets WHERE {DAYS}")])
def test_the_rest_of_the_sql_stays(demo, monkeypatch, question, sql, right):  # noqa: F811
    rows, error, calls = ask(monkeypatch, question, sql)
    assert (rows, error, calls) == (truth(demo, right), None, 1) and rows


@pytest.mark.parametrize("sql", [
    # a date mixed with another condition
    count(f"({P2} OR created_at >= '2026-10-01')"), count(f"{P2} OR created_at >= '2026-10-01'"), count(f"({P2} AND created_at >= '2026-10-01')"),
    # can't be taken apart
    f"SELECT COUNT(*) FROM (SELECT * FROM tickets WHERE created_at >= '2026-10-01') WHERE {P2}", f"WITH t AS (SELECT * FROM tickets) SELECT COUNT(*) FROM t WHERE {P2}",
    "SELECT priority, COUNT(*) FROM tickets GROUP BY priority HAVING COUNT(*) > 1", count(f"{P2} AND category = 'a' OR created_at > '2026-10-01'"),
    # a date outside WHERE
    f"SELECT SUM(CASE WHEN created_at >= '2026-10-01' THEN 1 ELSE 0 END) FROM tickets WHERE {P2}",
    f"SELECT SUM(strftime('%m', created_at) = '10') FROM tickets WHERE {P2}",
    f"SELECT SUM(CASE WHEN created_at LIKE '2026-10%' THEN 1 ELSE 0 END) FROM tickets WHERE {P2}",
    f"SELECT ticket_id, DATE(created_at) day FROM tickets WHERE {P2} AND day >= '2026-10-01'", count(f"{P2} AND (created_at >= '2026-10-01' OR resolved_at IS NULL)"),
    f"SELECT COUNT(*) FILTER (WHERE created_at >= '2026-10-01') FROM tickets WHERE {P2}",
    f"SELECT DATE(resolved_at), COUNT(*) FROM tickets WHERE {P2} GROUP BY 1",
    f"SELECT ticket_id FROM tickets WHERE {P2} ORDER BY resolved_at DESC LIMIT 5",
    f"SELECT ticket_id, strftime('%d', created_at) AS day FROM tickets WHERE {P2} AND day < '16'",
    # a time of day, a weekday, or a date in a form that code does not know
    count(f"{P2} AND strftime('%w', created_at) = '1'"), count(f"{P2} AND strftime('%H', created_at) < '12'"), count(f"{P2} AND time(created_at) < '12:00'"),
    count(f"{P2} AND substr(created_at, 12, 2) < '12'"), count(f"{P2} AND julianday(created_at) >= julianday('2026-10-01')"),
    count(f"{P2} AND DATE(created_at) = DATE(resolved_at)"), count(f"{P2} AND created_at IS NULL")])
def test_sql_that_code_can_not_change_for_certain_is_refused(demo, monkeypatch, sql):  # noqa: F811
    result = ask(monkeypatch, "how many P2 tickets from 1 to 15 October 2026", sql)
    assert refused(result) and str(result[1]) == ask_checks.DAYS_NOT_SET


def test_the_new_sql_must_pass_the_other_checks(cache, demo, monkeypatch):  # noqa: F811
    dates = "created_at >= '2026-10-01'"
    assert refused(ask(monkeypatch, Q42, count(f"status = 'Closed' AND {dates}"), count(f"status = 'Closed' AND {dates}")))
    assert saved_count() == 0
    assert ask(monkeypatch, Q42, count(f"status = 'Closed' AND {dates}"), count(f"{RESOLVED} AND {dates}")) == ([[28]], None, 2)


def test_no_second_filter_when_the_sql_is_checked_again(cache, demo, monkeypatch):  # noqa: F811
    """A saved SQL goes through the same steps."""
    chat = Replies(monkeypatch, count(RESOLVED))
    first, second = (ask_data.answer_question(Q42) for _ in range(2))
    assert first[0] == second[0] and first[0].count("BETWEEN") == 1 and second[1].values.tolist() == [[28]] and len(chat.prompts) == 1


def test_a_question_without_a_range_is_not_changed(demo, monkeypatch):  # noqa: F811
    sql = count("created_at >= '2026-10-01' AND created_at < '2026-11-01'")
    monkeypatch.setattr(ask_data, "limit_to_days", None)  # would fail if it were called
    assert ask(monkeypatch, "how many tickets in October 2026", sql) == ([[122]], None, 1)


def test_a_day_of_the_first_reply_is_refused(demo, monkeypatch):  # noqa: F811
    """Code would write created_at: 26 instead of 25 for 1 to 10 November. An average of tickets created then is still answered."""
    sql = count("first_response_at >= '2026-11-01' AND first_response_at < '2026-11-11'")
    result = ask(monkeypatch, "how many tickets got their first response from 1 to 10 November 2026", sql)
    assert refused(result) and str(result[1]) == ask_checks.DAYS_NOT_SET
    average = "SELECT AVG(actual_response_mins) AS m FROM tickets WHERE created_at >= '2026-11-01'"
    rows, error, _ = ask(monkeypatch, "average first response time in minutes from 1 to 10 November 2026", average)
    assert error is None and rows == truth(demo, "SELECT AVG(actual_response_mins) FROM tickets WHERE DATE(created_at) BETWEEN '2026-11-01' AND '2026-11-10'")
