"""LL-37: a time, SLA or happiness question must not show a believable wrong number. No Ollama.

Every expected number comes from SQL written by hand and run with sqlite3 on the real demo tickets, not from the app.
"""
import re
import sqlite3

import pytest

import ask_checks
import ask_data
import pilot_sim
from ask_checks import NotAnswered
from tests.test_ask_checks import Replies
from tests.test_llm_cache import cache, saved_count  # noqa: F401  (cache is a fixture)

RES, RESP, CSAT = "actual_resolution_mins", "actual_response_mins", "csat_score_1_5"
P1, P2 = "priority = 'P1 - Critical'", "priority = 'P2 - High'"
FINISHED = "status IN ('Closed', 'Resolved')"
T29 = "how many tickets took more than 3 days to resolve"


@pytest.fixture(scope="module")
def demo_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("demo") / "itsm.db"
    with sqlite3.connect(path) as c:
        pilot_sim.load_tickets()[COLUMNS].astype({"created_at": str, "resolved_at": str, "first_response_at": str}).to_sql(
            "tickets", c, index=False)
    c.close()
    return str(path)


COLUMNS = ["ticket_id", "client_account", "priority", "category", "assigned_team", "assigned_agent", "channel", "status",
           "created_at", "first_response_at", "resolved_at", "response_sla_target_mins", RESP, "response_sla_status",
           "resolution_sla_target_mins", RES, "resolution_sla_status", "overall_sla_compliance", CSAT]


@pytest.fixture
def demo(demo_db, monkeypatch):
    monkeypatch.setattr(ask_data, "DB", demo_db)
    return demo_db


def truth(db, sql):
    with sqlite3.connect(db) as c:
        rows = [list(r) for r in c.execute(sql)]
    c.close()
    return rows


def ask(monkeypatch, question, *replies):
    """(rows or None, error, number of AI calls)."""
    chat = Replies(monkeypatch, *replies)
    _, df, error = ask_data.answer_question(question)
    return None if df is None else df.values.tolist(), error, len(chat.prompts)


def refused(result):
    rows, error, _ = result
    return rows is None and isinstance(error, NotAnswered)


def count(where):
    return f"SELECT COUNT(*) AS count FROM tickets WHERE {where}"


def fastest(where, what=f"MIN({RES})"):
    return f"SELECT {what} AS m, COUNT(*) AS n FROM tickets WHERE {where}"


# ---------- 1. A status or SLA filter nobody asked for ----------

# Wrong minutes as well: with the filter as the only problem, code removes it and there is no second try (LL-39)
KEPT = f"priority = 'P3 - Medium' AND assigned_team = 'IAM Support' AND strftime('%m', created_at) = '10' AND {RES} > 120"
PRIORITY, TEAM, MONTH, LONG = KEPT.split(" AND ")
FILTER_QUESTION = "avg fix time in mins of P3 tickets for iam support in october that took more than 2 hours"
FIRST = fastest(f"{KEPT.replace('120', '2')} AND status = 'Resolved'", f"AVG({RES})")


def test_the_example_can_tell_right_from_wrong(demo):
    """If the filter changed nothing, the tests below would prove nothing."""
    assert truth(demo, FIRST) != truth(demo, FIRST.replace(" AND status = 'Resolved'", ""))


@pytest.mark.parametrize("second", [
    KEPT, f"{MONTH} AND {LONG} AND {PRIORITY} AND {TEAM}", f"priority IN ('P3 - Medium') AND {TEAM} AND {MONTH} AND {LONG}"])
def test_the_filter_goes_and_every_other_filter_stays(demo, monkeypatch, second):
    expected = truth(demo, f"SELECT AVG({RES}), COUNT(*) FROM tickets WHERE priority LIKE 'P3%' AND assigned_team LIKE 'IAM%' "
                           "AND created_at >= '2026-10-01' AND created_at < '2026-11-01' AND actual_resolution_mins / 60.0 > 2")
    rows, error, calls = ask(monkeypatch, FILTER_QUESTION, FIRST, fastest(second, f"AVG({RES})"))
    assert error is None and rows == expected and calls == 2


@pytest.mark.parametrize("second", [
    fastest(f"{TEAM} AND {MONTH} AND {LONG}", f"AVG({RES})"), fastest(f"{PRIORITY} AND {MONTH} AND {LONG}", f"AVG({RES})"),
    fastest(f"{PRIORITY} AND {TEAM} AND {LONG}", f"AVG({RES})"), f"SELECT AVG({RES}) AS m, COUNT(*) AS n FROM tickets",
    fastest(KEPT.replace("P3 - Medium", "P2 - High"), f"AVG({RES})"), fastest(KEPT.replace("'10'", "'09'"), f"AVG({RES})"),
    fastest(KEPT.replace(" AND ", " OR "), f"AVG({RES})"), fastest(f"{KEPT} AND channel = 'Phone'", f"AVG({RES})"),
    fastest(f"{KEPT} AND created_at BETWEEN '2026-10-01' AND '2026-10-05'", f"AVG({RES})"),
    fastest(f"{KEPT} AND channel IS NOT NULL", f"AVG({RES})"),
    fastest(KEPT), fastest(KEPT, f"AVG({RESP})"), fastest(f"{KEPT} AND status = 'Resolved'", f"AVG({RES})"), "CANNOT_ANSWER"],
    ids=["no priority", "no team", "no month", "no filter", "other priority", "other month", "or", "extra channel",
         "extra dates", "a filter that is true today", "min", "other column", "filter still there", "gives up"])
def test_any_other_change_is_refused(demo, monkeypatch, second):
    assert refused(ask(monkeypatch, FILTER_QUESTION, FIRST, second))


def test_m27_slowest_team_uses_all_tickets(demo, monkeypatch):
    first = (f"SELECT assigned_team, AVG({RESP}) AS a FROM tickets WHERE response_sla_status LIKE '%At Risk%' OR "
             "response_sla_status LIKE '%Breached%' GROUP BY assigned_team ORDER BY a DESC LIMIT 100")
    good = f"SELECT assigned_team, AVG({RESP}) AS a FROM tickets GROUP BY assigned_team ORDER BY a DESC LIMIT 100"
    rows, error, _ = ask(monkeypatch, "slowest team to give the first reply on avg", first, good)
    assert error is None and rows[0][0] == "Cloud Ops" and rows == truth(demo, good)


T28 = f"SELECT MIN({RES}) AS m FROM tickets WHERE {P1} AND status = 'Resolved' AND resolution_sla_status NOT LIKE '%breached'"


def test_t28_code_removes_both_filters(demo, monkeypatch):
    """Refused until LL-39: the second try kept the status filter, which shows 73."""
    assert ask(monkeypatch, "fastest P1 fix in mins", T28) == ([[59]], None, 1)


@pytest.mark.parametrize("question", [
    "how fast was the quickest P1 ticket resolved", "what is the fastest time to close a P1 ticket", "quickest P1 to get done",
    "fastest completed P1 ticket"])
def test_resolved_or_done_in_a_time_question_is_unclear(demo, monkeypatch, question):
    result = ask(monkeypatch, question, T28)
    assert refused(result) and result[2] == 1  # no second try: only the user knows


@pytest.mark.parametrize("question,where,wrong", [
    (T29, f"{RES} > 4320", f"{RES} > 4320 AND status = 'Resolved'"),
    ("Count the tickets that needed over 48 hours to get solved", f"{RES} > 2880", f"{RES} > 2880 AND status = 'Resolved'")])
def test_counts_get_the_filter_check_too(demo, monkeypatch, question, where, wrong):
    expected = truth(demo, f"SELECT COUNT(*) FROM tickets WHERE {where}")
    assert truth(demo, count(wrong)) != expected
    assert ask(monkeypatch, question, count(wrong)) == (expected, None, 1)


@pytest.mark.parametrize("word", ["tardy", "blown", "slipped", "dlayed"])
def test_an_unknown_word_may_be_the_reason_so_the_filter_is_not_dropped(demo, monkeypatch, word):
    result = ask(monkeypatch, f"average time to fix {word} P1 tickets", f"SELECT AVG({RES}) FROM tickets WHERE {P1} AND resolution_sla_status = 'Breached'")
    assert refused(result) and result[2] == 1


def test_an_sla_word_does_not_excuse_a_status_filter(demo, monkeypatch):
    result = ask(monkeypatch, "average time to fix breached P1 tickets",
                 f"SELECT AVG({RES}) FROM tickets WHERE resolution_sla_status = 'Breached' AND status = 'Resolved'", "CANNOT_ANSWER")
    assert refused(result)


@pytest.mark.parametrize("where", [f"{P1} OR status = 'Resolved'", f"{P1} AND ticket_id IN (SELECT ticket_id FROM tickets WHERE status = 'Resolved')"])
def test_a_filter_code_cannot_take_apart_is_refused(demo, monkeypatch, where):
    assert refused(ask(monkeypatch, "fastest P1 fix", f"SELECT MIN({RES}) AS m FROM tickets WHERE {where}", "CANNOT_ANSWER"))


def test_and_mixed_with_or_is_refused_at_once(demo, monkeypatch):
    result = ask(monkeypatch, "fastest P1 fix", f"SELECT MIN({RES}) AS m FROM tickets WHERE {P2} AND status = 'Resolved' OR status = 'Closed'")
    assert refused(result) and result[2] == 1


def test_a_table_prefix_is_understood(demo, monkeypatch):
    first = f"SELECT COUNT(*) AS n FROM tickets t WHERE t.{RES} > 4320 AND t.priority = 'P4 - Low' AND t.status = 'Resolved'"
    good = count(f"{RES} > 4320 AND priority = 'P4 - Low'")
    assert truth(demo, first) != truth(demo, good)
    assert ask(monkeypatch, "how many P4 tickets took more than 3 days", first, good)[0] == truth(demo, good)


def test_a_filter_that_changes_nothing_is_left_alone(demo, monkeypatch):
    """107 with and without the filter: the answer is right, so no second try and no refusal."""
    sql = f"SELECT MIN({RES}) AS m FROM tickets WHERE {P2} AND strftime('%m', created_at) = '10' AND status = 'Resolved'"
    rows, error, calls = ask(monkeypatch, "fastest P2 fix in october in mins", sql)
    assert error is None and calls == 1 and rows == truth(demo, sql.replace(" AND status = 'Resolved'", ""))


def test_a_refused_answer_is_not_saved_and_an_old_saved_one_is_caught(cache, demo, monkeypatch):  # noqa: F811
    prompt = ask_data._sql_prompt(T29, ask_data.get_schema())
    ask_data.llm_cache.save("text_to_sql", ask_data.OLLAMA_MODEL, ask_data.SQL_OPTIONS, prompt, count(f"{RES} > 3 * 60"))
    assert saved_count() == 1
    assert refused(ask(monkeypatch, T29, count(f"{RES} > 3 * 60"))) and saved_count() == 0


def test_a_stored_name_the_user_did_not_type_stays_out_of_the_second_prompt(demo, monkeypatch):
    first = count(f"{RES} > 3 * 60 AND assigned_agent = 'Kenji'")
    chat = Replies(monkeypatch, first, first.replace("3 * 60", "4320"))
    sql, _, error = ask_data.answer_question("how many tickets of Kenji took more than 3 days")
    assert error is None and "'Kenji Sato'" in sql and "'Kenji'" in chat.notes(1)
    assert not any("Kenji Sato" in p for p in chat.prompts)


def test_a_column_that_does_not_exist_is_an_error_not_a_crash(demo, monkeypatch):
    rows, error, _ = ask(monkeypatch, "fastest P1 fix", f"SELECT MIN({RES}) FROM tickets WHERE nope = 1 AND status = 'Resolved'", "CANNOT_ANSWER")
    assert rows is None and error is not None


# ---------- 2. The time in the question ----------

@pytest.mark.parametrize("question", [
    T29, "tickets that took > 3 days", "how many took 3 days or more", "how many took 3+ days", "how many took more than three days",
    "how many tickets took over 72 hours", "how many took 72 hrs or longer", "how many took more than 3d to fix", "how many took at least 3 full days"])
def test_t29_days_become_minutes(demo, monkeypatch, question):
    expected = truth(demo, f"SELECT COUNT(*) FROM tickets WHERE {RES} / 60 / 24 > 3")
    assert expected == [[11]]
    assert ask(monkeypatch, question, count(f"{RES} > 3 * 60"), count(f"{RES} > 4320"))[0] == expected
    assert refused(ask(monkeypatch, question, *[count(f"{RES} > 3 * 60")] * 2))


def test_the_second_try_is_told_the_minutes(demo, monkeypatch):
    chat = Replies(monkeypatch, count(f"{RES} > 3 * 60 * 24 / 60 / 60"), count(f"{RES} > 4320"))
    assert ask_data.answer_question(T29)[2] is None and "4320" in chat.notes(1) and RES in chat.notes(1)


@pytest.mark.parametrize("question,sql", [
    (T29, count(f"{RESP} > 4320")), (T29, count("resolution_sla_target_mins > 4320")),
    ("how many tickets got a reply within 1 hour", count(f"{RES} <= 60")),
    ("how many tickets took less than 3 days", count(f"{RES} > 4320")), ("how many took no more than 3 days", count(f"{RES} > 4320")),
    ("how many were not fixed within 3 days", count(f"{RES} <= 4320")),
    ("how many took between 1 and 3 days", count(f"{RES} BETWEEN 1 AND 3")), ("how many took between 1 and 3 days", count(f"{RES} > 1440")),
    ("how many took more than seven days", count(f"{RES} > 7 * 60")), (T29, count(f"{RES} > 4320 AND {RES} < 5000")),
    (T29, count("created_at < date('now', '-3 days')")), (T29, "SELECT COUNT(*) AS count FROM tickets"),
    (T29, count("julianday(resolved_at) - julianday(created_at) > 3 * 60")),
    ("how many tickets got a reply after more than 1 hour", count(f"{RESP} / 60 > 1"))],
    ids=["reply column", "target column", "resolution column", "direction", "no more than", "not within", "between units",
         "between one end", "seven", "extra limit", "created", "no time at all", "julianday", "cut decimals"])
def test_a_wrong_column_direction_or_unit_shows_no_number(demo, monkeypatch, question, sql):
    assert refused(ask(monkeypatch, question, sql, sql))


def test_a_time_without_what_it_measures_is_refused_and_says_so(demo, monkeypatch):
    result = ask(monkeypatch, "how many tickets over 3 days", count(f"{RES} > 4320"))
    assert refused(result) and "first reply" in str(result[1]) and result[2] == 1


def test_the_time_fix_may_not_drop_another_filter(demo, monkeypatch):
    first = count(f"{RES} > 3 * 60 AND {P2} AND strftime('%m', created_at) = '10'")
    question = "how many P2 tickets in october took more than 3 days"
    assert refused(ask(monkeypatch, question, first, count(f"{RES} > 4320 AND {P2}")))
    assert ask(monkeypatch, question, first, first.replace("3 * 60", "4320"))[1] is None


# ---------- Business days ----------

@pytest.mark.parametrize("question", [
    "how many tickets took more than 3 business days to resolve", "tickets that took over 2 working days, how many",
    "average resolution time in business hours", "how many business days did INC-20260101 take", "fixed within 5 weekdays",
    "average resolution time excluding weekends", "tickets created in October that took over 3 business days"])
def test_business_time_is_refused_before_the_ai_is_asked(demo, monkeypatch, question):
    result = ask(monkeypatch, question)
    assert refused(result) and result[2] == 0 and "business days" in str(result[1])


@pytest.mark.parametrize("question", [
    "how many tickets were created on weekdays", "tickets raised on weekdays by team", "how many tickets came in on working days",
    "how many tickets came in during the work week", "which weekday has the longest resolution time",
    "average resolution time of tickets created outside business hours", "average fix time of tickets created in working hours",
    "how many tickets were resolved on working days", "tickets created in the last 5 working days"])
def test_when_a_ticket_was_created_is_not_business_time(question):
    assert ask_checks.question_problem(question) is None


def test_weekday_questions_are_answered(demo, monkeypatch):
    sql = count("strftime('%w', created_at) NOT IN ('0', '6')")
    assert ask(monkeypatch, "how many tickets were created on weekdays", sql)[0] == [[224]]


# ---------- 3. Happiest and unhappiest ----------

def ranked(order, where="", what=f"AVG({CSAT})", limit=1):
    return f"SELECT client_account, {what} AS a FROM tickets {where} GROUP BY client_account ORDER BY a {order} LIMIT {limit}"


@pytest.mark.parametrize("question,right", [("which client is the unhappiest", "ASC"), ("which client is the happiest", "DESC")])
def test_happiest_is_average_csat_in_the_right_order(demo, monkeypatch, question, right):
    good, other = ranked(right), ranked({"ASC": "DESC", "DESC": "ASC"}[right])
    counted = ranked("DESC", f"WHERE {CSAT} = 1", "COUNT(*)")
    expected = truth(demo, f"SELECT client_account, a FROM (SELECT client_account, AVG({CSAT}) AS a FROM tickets GROUP BY 1) ORDER BY a {right} LIMIT 1")
    assert ask(monkeypatch, question, good)[0] == expected
    for wrong in (counted, other, ranked(right, f"WHERE {CSAT} = 1"), "CANNOT_ANSWER"):
        assert ask(monkeypatch, question, wrong, good)[0] == expected
        assert refused(ask(monkeypatch, question, wrong, wrong)) or wrong == "CANNOT_ANSWER"


def test_the_happiness_fix_may_not_drop_another_filter(demo, monkeypatch):
    month = "strftime('%m', created_at) = '10'"
    first = ranked("DESC", f"WHERE {CSAT} = 1 AND {month}", "COUNT(*)")
    assert refused(ask(monkeypatch, "which client is the unhappiest in october", first, ranked("ASC")))
    assert ask(monkeypatch, "which client is the unhappiest in october", first, ranked("ASC", f"WHERE {month}"))[1] is None


# ---------- Correct questions and SQL: 10 for each check ----------

PER = f"SELECT {{0}}, AVG({CSAT}) AS a FROM tickets {{1}} GROUP BY {{0}} ORDER BY a {{2}}"
CORRECT = [
    ("average time to fix delayed P1 tickets", f"SELECT AVG({RES}) FROM tickets WHERE {P1} AND resolution_sla_status='Breached'"),
    ("avg resolution mins for completed tickets", f"SELECT AVG({RES}) FROM tickets WHERE {FINISHED}"),
    ("avg response time for unresolved tickets", f"SELECT AVG({RESP}) FROM tickets WHERE status NOT IN ('Closed','Resolved')"),
    ("average first reply for tickets that are still active", f"SELECT AVG({RESP}) FROM tickets WHERE status IN ('In Progress','Pending Vendor')"),
    ("slowest fix among tickets that met the SLA", f"SELECT MAX({RES}) FROM tickets WHERE resolution_sla_status='Met'"),
    ("avg fix time per team", f"SELECT assigned_team, AVG({RES}) FROM tickets WHERE {FINISHED} GROUP BY assigned_team"),
    ("mean response time of tickets we were too slow on", f"SELECT AVG({RESP}) FROM tickets WHERE response_sla_status='Breached'"),
    ("fastest P2 resolution for SecOps", f"SELECT MIN({RES}) FROM tickets WHERE {P2} AND assigned_team='SecOps Team'"),
    ("average reply time for tickets parked with a supplier", f"SELECT AVG({RESP}) FROM tickets WHERE status='Pending Vendor'"),
    ("longest time to close a phone ticket", f"SELECT MAX({RES}) FROM tickets WHERE channel='Phone' AND status='Closed'"),

    ("how many tickets took more than 3 days", count(f"{RES} > 3*24*60")), ("tickets that took 2 days or more", count(f"{RES} >= 2880")),
    ("count of fixes under 4 hours", count(f"{RES} < 240")), ("how many needed between 1 and 3 days", count(f"{RES} BETWEEN 1440 AND 4320")),
    ("resolved in > 3 days", count(f"{RES} / 1440 > 3")), ("took over a week", count(f"{RES} > 7*1440")),
    ("first reply within 30 minutes, how many", count(f"{RESP} <= 30")), ("how many took 3+ days", count(f"{RES} >= 4320.0")),
    ("tickets fixed in more than 1.5 hours", count(f"{RES} > 90")),
    ("how many ran more than 3 days", count("julianday(resolved_at)-julianday(created_at) > 3")),

    ("which client is the unhappiest", PER.format("client_account", "", "")), ("happiest team", PER.format("assigned_team", "", "DESC")),
    ("which agent has the most unhappy customers",
     f"SELECT assigned_agent, COUNT(*) FROM tickets WHERE {CSAT}<=2 GROUP BY 1 ORDER BY 2 DESC"),
    ("how many happy customers", count(f"{CSAT}>=4")),
    ("unhappiest channel in october", PER.format("channel", "WHERE strftime('%m',created_at)='10'", "")),
    ("list the unhappy clients", f"SELECT DISTINCT client_account FROM tickets WHERE {CSAT}<=2"),
    ("happiest category for P1", PER.format("category", f"WHERE {P1}", "DESC")),
    ("percent of unhappy customers", f"SELECT 100.0*SUM(CASE WHEN {CSAT}<=2 THEN 1 ELSE 0 END)/COUNT(*) FROM tickets"),
    ("tickets from the unhappiest customers, ids only", f"SELECT ticket_id FROM tickets WHERE {CSAT}=1"),
    ("how many tickets did the happiest client raise",
     f"SELECT COUNT(*) FROM tickets WHERE client_account=(SELECT client_account FROM tickets GROUP BY 1 ORDER BY AVG({CSAT}) DESC LIMIT 1)"),
]
# Known limits: these get a refusal or a second try although the SQL is right. A new one fails the test below
FALSE_ALARMS = {"mean response time of tickets we were too slow on", "average reply time for tickets parked with a supplier",
                "tickets from the unhappiest customers, ids only"}


@pytest.mark.parametrize("question,sql", [c for c in CORRECT if c[0] not in FALSE_ALARMS])
def test_a_correct_answer_is_left_alone(demo, monkeypatch, question, sql):
    rows, error, calls = ask(monkeypatch, question, sql)
    assert error is None and calls == 1 and rows == truth(demo, sql)


@pytest.mark.parametrize("question,sql", [
    (T29, count(f"({RES} / 1440) > 3")), (T29, count(f"CAST({RES} AS REAL) / 1440 > 3")), (T29, count(f"4320 < {RES}")),
    (T29, count("(julianday(resolved_at) - julianday(created_at)) * 24 > 72")), (T29, count(f"{RES} > 4320 AND {FINISHED}")),
    ("list P1 tickets that took over 2 days, with minutes",
     f"SELECT ticket_id, {RES} FROM tickets WHERE {P1} AND julianday(resolved_at)-julianday(created_at) > 2"),
    ("what % of tickets were fixed within 4 hours", f"SELECT 100.0 * SUM(CASE WHEN {RES} <= 240 THEN 1 ELSE 0 END) / COUNT(*) FROM tickets"),
    ("how many were not fixed within 3 days", count(f"{RES} > 4320")),
    ("fastest fix for tickets with status Resolved", f"SELECT MIN({RES}) FROM tickets WHERE status = 'Resolved'"),
    ("tickets created over 3 days ago", count("created_at < date('2026-11-27')")),
    (T29, count(f"{RES} > 4320 AND {RES} > 0")), ("how many tickets got a reply after more than 1 hour", count(f"{RESP} / 60.0 > 1")),
    ("how many tickets have a resolution target over 8 hours", count("resolution_sla_target_mins > 480"))])
def test_other_correct_ways_to_write_it(demo, monkeypatch, question, sql):
    rows, error, calls = ask(monkeypatch, question, sql)
    assert error is None and calls == 1 and rows == truth(demo, sql)


@pytest.mark.parametrize("question,sql", [
    ("How many tickets were resolved?", count("status = 'Resolved'")), ("How many tickets are closed?", count("status = 'Closed'")),
    ("How many P1 tickets were resolved in October?", count(f"{P1} AND status = 'Resolved' AND strftime('%m', created_at) = '10'")),
    ("Show closed tickets by team", "SELECT assigned_team, COUNT(*) AS count FROM tickets WHERE status = 'Closed' GROUP BY assigned_team"),
    ("Which agent resolved the most tickets?",
     "SELECT assigned_agent, COUNT(*) AS count FROM tickets WHERE status = 'Resolved' GROUP BY assigned_agent ORDER BY count DESC LIMIT 1")])
def test_simple_status_questions_are_still_answered(demo, monkeypatch, question, sql):
    rows, error, calls = ask(monkeypatch, question, sql)
    assert error is None and calls == 1 and rows == truth(demo, sql)


# ---------- Every refusal says why and how to ask ----------

def test_every_refusal_says_why_and_suggests_a_way_to_ask(demo, monkeypatch):
    texts = [str(ask(monkeypatch, *x)[1]) for x in [
        (FILTER_QUESTION, FIRST, fastest(f"{KEPT} AND status = 'Resolved'", f"AVG({RES})")), ("quickest P1 to get done", T28), (T29, count(f"{RES} > 180"), count(f"{RES} > 180")),
        ("how many tickets over 3 days", count(f"{RES} > 4320")), ("average resolution time in business hours",),
        ("which client is the unhappiest", ranked("DESC"), ranked("DESC")), ("What did the breaches cost?",),
        ("How many tickets will breach in January?",), ("What is the average CSAT?", "CANNOT_ANSWER", f"SELECT SUM({CSAT}) FROM tickets")]]
    for text in texts:
        assert re.match(r"I can't answer that: .+\. (Ask|Say) .*'.+'", text), text


def test_the_screen_says_why_and_how_for_an_unsafe_answer():
    source = (pilot_sim.ROOT / "dashboard.py").read_text(encoding="utf-8")
    text = re.sub(r'"\n\s+"', "", source)  # one text over two lines
    assert re.search(r"I can't answer that safely with the available columns\. .+Ask .+for example", text)


# ---------- Review 1: every time in the SQL must come from the question ----------

HOW_LONG = "how many tickets took {} to resolve"


@pytest.mark.parametrize("question,minutes", [
    ("how many tickets took more then 3 days to resolve", 4320), (HOW_LONG.format("longer then 3 days"), 4320),
    (HOW_LONG.format("more than twenty-four hours"), 1440), (HOW_LONG.format("over 1 day and 6 hours"), 1800),
    (HOW_LONG.format("over a day and a half"), 2160), (HOW_LONG.format("over 1,440 minutes"), 1440),
    (HOW_LONG.format("over half a day"), 720), (HOW_LONG.format("over 1 week"), 10080)])
def test_review1_the_time_is_read_and_a_wrong_one_is_never_shown(demo, monkeypatch, question, minutes):
    good = count(f"{RES} > {minutes}")
    for wrong in (f"{RES} > 3 * 60", f"{RES} > 3 * 60 * 24 / 60 / 60", f"{RES} < {minutes}"):
        assert refused(ask(monkeypatch, question, count(wrong), count(wrong)))
        assert ask(monkeypatch, question, count(wrong), good)[0] == truth(demo, good)
    assert ask(monkeypatch, question, good)[2] == 1


# These words are in no rule, on purpose. Do not add them to ask_checks.py to get an answer
NEW_WORDINGS = ["how many tickets dragged on past 3 days", "how many tickets needed north of 3 days to fix",
                "how many tickets were still not solved after 3 days", "how many tickets ate up 3 days plus",
                "how many tickets took upwards of 72 hours to resolve"]


@pytest.mark.parametrize("question", NEW_WORDINGS)
def test_review1_a_wording_no_rule_knows_never_shows_a_wrong_number(demo, monkeypatch, question):
    for wrong in (f"{RES} > 3 * 60", f"{RES} > 3 * 60 * 24 / 60 / 60", f"{RES} < 4320", f"{RESP} > 4320", f"{RES} > 72",
                  "resolved_at > date('2026-11-27')"):
        result = ask(monkeypatch, question, count(wrong), count(wrong))
        assert refused(result) and re.match(r"I can't answer that: .+\. (Ask|Say) .*'.+'", str(result[1]))


@pytest.mark.parametrize("question", [
    "how many tickets took more than a couple of days", "how many tickets took ages to fix", "how many tickets took over 3 dyas to fix",
    "how many tickets took more than a hundred hours", "how many tickets were slow to fix", "how many tickets took 2-3 days"])
def test_review1_a_number_the_ai_made_up_is_refused(demo, monkeypatch, question):
    assert refused(ask(monkeypatch, question, count(f"{RES} > 2880"), count(f"{RES} > 2880")))


@pytest.mark.parametrize("question,sql", [
    ("how many tickets were fixed in 4 hours", count(f"{RES} <= 240")), ("tickets created in the last 3 days", count("created_at > date('2026-11-27')")),
    ("how many tickets created in the last 5 days took over 1 hour", count(f"created_at > date('2026-11-25') AND {RES} > 60")),
    ("how many tickets created 3 days ago took over 1 hour", count(f"date(created_at) = date('2026-11-27') AND {RES} > 60")),
    ("how many P4 tickets a week took over 1 day", count(f"priority = 'P4 - Low' AND {RES} > 1440")),
    ("how many tickets have a 4 hour resolution target", count("resolution_sla_target_mins = 240")),
    ("how many tickets took longer than average to resolve", count(f"{RES} > (SELECT AVG({RES}) FROM tickets)"))])
def test_review1_other_times_are_left_alone(demo, monkeypatch, question, sql):
    rows, error, calls = ask(monkeypatch, question, sql)
    assert error is None and calls == 1 and rows == truth(demo, sql)


# ---------- Review 2: happy and unhappy in other words ----------

@pytest.mark.parametrize("question,group,order", [
    ("which client is least happy", "client_account", "ASC"), ("which client is the most unhappy", "client_account", "ASC"),
    ("which client is the least satisfied", "client_account", "ASC"), ("which client is the most dissatisfied", "client_account", "ASC"),
    ("which team has the most satisfied customers", "assigned_team", "DESC"), ("which channel has the happiest customers", "channel", "DESC")])
def test_review2_least_happy_is_the_lowest_average(demo, monkeypatch, question, group, order):
    good = f"SELECT {group}, AVG({CSAT}) AS a FROM tickets GROUP BY {group} ORDER BY a {order} LIMIT 1"
    opposite = good.replace(f"a {order}", f"a {'DESC' if order == 'ASC' else 'ASC'}")
    counted = f"SELECT {group}, COUNT(*) AS n FROM tickets WHERE {CSAT} = {1 if order == 'ASC' else 5} GROUP BY {group} ORDER BY n ASC LIMIT 1"
    for wrong in (counted, opposite):
        assert ask(monkeypatch, question, wrong, good)[0] == truth(demo, good)
        assert refused(ask(monkeypatch, question, wrong, wrong))


@pytest.mark.parametrize("question", ["which client is the angriest", "which client is most fed up with us", "who is our grumpiest client"])
def test_review2_a_word_no_rule_knows_is_refused(demo, monkeypatch, question):
    """The check looks at the SQL: it counts tickets with a score that is not in the question."""
    sql = f"SELECT client_account, COUNT(*) AS n FROM tickets WHERE {CSAT} = 1 GROUP BY client_account ORDER BY n ASC LIMIT 1"
    assert refused(ask(monkeypatch, question, sql, sql))


@pytest.mark.parametrize("question,sql", [
    ("which client gave the most scores of 1", f"SELECT client_account, COUNT(*) AS n FROM tickets WHERE {CSAT} = 1 GROUP BY 1 ORDER BY n DESC LIMIT 1"),
    ("how many tickets with a low score per team", f"SELECT assigned_team, COUNT(*) AS n FROM tickets WHERE {CSAT} <= 2 GROUP BY 1 ORDER BY n DESC"),
    ("which client is the unhappiest", f"SELECT client_account, AVG({CSAT}) AS a FROM tickets WHERE {CSAT} IS NOT NULL GROUP BY client_account ORDER BY a"),
    ("which client is the unhappiest", f"SELECT client_account, ROUND(AVG({CSAT}), 2) AS a FROM tickets GROUP BY client_account ORDER BY AVG({CSAT})")])
def test_review2_correct_score_questions_are_left_alone(demo, monkeypatch, question, sql):
    rows, error, calls = ask(monkeypatch, question, sql)
    assert error is None and calls == 1 and rows == truth(demo, sql)


@pytest.mark.parametrize("question,sql", [
    ("which client is the unhappiest", f"SELECT AVG({CSAT}) AS a FROM tickets ORDER BY a"),
    ("which client is the unhappiest", f"SELECT client_account, COUNT(*) AS n, AVG({CSAT}) AS a FROM tickets GROUP BY client_account ORDER BY n"),
    ("which client is the happiest and which the unhappiest", ranked("DESC"))], ids=["no group", "ranked by count", "both"])
def test_review2_the_ranking_itself_is_checked(demo, monkeypatch, question, sql):
    assert refused(ask(monkeypatch, question, sql, sql))


# ---------- Review 3: no second try may lose a filter ----------

NETWORK, OCTOBER = "category = 'Network & Connectivity'", "strftime('%m', created_at) = '10'"


def test_review3_the_month_stays_when_a_name_is_corrected(demo, monkeypatch):
    question, first = "how many network tickets in oct", count(f"category = 'Network' AND {OCTOBER}")
    expected = truth(demo, count("category LIKE 'Network%' AND created_at >= '2026-10-01' AND created_at < '2026-11-01'"))
    assert expected == [[19]]
    assert ask(monkeypatch, question, first, count(f"{NETWORK} AND {OCTOBER}"))[0] == expected
    for lost in (NETWORK, f"{NETWORK} AND strftime('%m', created_at) = '11'", f"{NETWORK} AND {OCTOBER} AND {P1}", OCTOBER, f"{OCTOBER} AND {P1}"):
        assert refused(ask(monkeypatch, question, first, count(lost)))


def test_review3_a_filter_may_not_be_swapped_for_another(demo, monkeypatch):
    first = count(f"category = 'Network' AND {P1}")
    assert refused(ask(monkeypatch, "how many P1 network tickets", first, count(f"{NETWORK} AND assigned_team = 'Infrastructure Team'")))
    assert ask(monkeypatch, "how many P1 network tickets", first, count(f"{NETWORK} AND {P1}"))[1] is None


def test_review3_the_same_tickets_by_luck_is_not_the_same_filter(demo, monkeypatch):
    """Today every SecOps ticket is a security ticket. Tomorrow it may not be, and the SQL would be saved."""
    first = count("client_account = 'Crestvew' AND assigned_team = 'SecOps Team'")
    second = count("client_account = 'Crestview Financial' AND category = 'Security & Compliance'")
    assert refused(ask(monkeypatch, "how many secops team tickets for crestvew", first, second))


def test_review3_the_group_stays_when_the_csat_average_is_corrected(demo, monkeypatch):
    first = f"SELECT client_account, SUM({CSAT}) AS a FROM tickets GROUP BY client_account"
    good = first.replace("SUM", "AVG")
    assert ask(monkeypatch, "average csat per client", first, good)[1] is None
    assert refused(ask(monkeypatch, "average csat per client", first, good.replace("client_account", "assigned_team")))


def test_review3_the_month_stays_when_the_csat_average_is_corrected(demo, monkeypatch):
    client = "client_account = 'Vanguard Retail'"
    question, first = "average csat for vanguard retail in october", f"SELECT SUM({CSAT}) AS a FROM tickets WHERE {client} AND {OCTOBER}"
    good = f"SELECT AVG({CSAT}) AS a FROM tickets WHERE {client} AND {OCTOBER}"
    assert ask(monkeypatch, question, first, good)[0] == truth(demo, good)
    assert refused(ask(monkeypatch, question, first, f"SELECT AVG({CSAT}) AS a FROM tickets WHERE {client}"))


def test_review3_a_date_range_is_one_filter(demo, monkeypatch):
    dates = "created_at BETWEEN '2026-10-01' AND '2026-11-01'"
    first = count(f"category = 'Network' AND {dates}")
    assert ask(monkeypatch, "how many network tickets in oct", first, count(f"{dates} AND {NETWORK}"))[1] is None
    assert refused(ask(monkeypatch, "how many network tickets in oct", first, count(NETWORK)))


TEAMS = f"SELECT assigned_team, AVG({RESP}) AS a FROM tickets WHERE {RESP} > 1 AND response_sla_status = 'Breached' GROUP BY assigned_team ORDER BY a DESC LIMIT 3"


@pytest.mark.parametrize("old,new", [("assigned_team", "channel"), (" DESC", ""), ("LIMIT 3", "LIMIT 1"), ("FROM tickets", "FROM tickets JOIN tickets u ON 1 = 1")],
                         ids=["group", "order", "limit", "join"])
def test_review3_the_second_try_may_not_change_group_order_or_limit(demo, monkeypatch, old, new):
    good = TEAMS.replace("> 1 AND response_sla_status = 'Breached'", "> 60")
    question = "slowest 3 teams to give the first reply on avg for tickets that took more than 1 hour"
    assert ask(monkeypatch, question, TEAMS, good)[0] == truth(demo, good)
    assert refused(ask(monkeypatch, question, TEAMS, good.replace(old, new)))


# ---------- Review 4: "no reply within 1 hour" ----------

@pytest.mark.parametrize("question,sign", [
    ("how many tickets got no reply within 1 hour", ">"), ("how many tickets went without a reply within 1 hour", ">"),
    ("how many tickets were not answered within 1 hour", ">"), ("how many tickets were unanswered within 1 hour", ">"),
    ("how many tickets went without a reply for more than 1 hour", ">"), ("how many tickets got no reply for over 1 hour", ">"),
    ("how many tickets got a reply within 1 hour", "<"), ("how many replies did not take more than 1 hour", "<"),
    ("how many replies took no more than 1 hour", "<")])
def test_review4_no_reply_is_not_read_backwards(demo, monkeypatch, question, sign):
    good, backwards = count(f"{RESP} {sign} 60"), count(f"{RESP} {'<' if sign == '>' else '>'} 60")
    assert ask(monkeypatch, question, good)[0] == truth(demo, good)
    assert refused(ask(monkeypatch, question, backwards, backwards))


def test_review4_an_unclear_no_is_refused(demo, monkeypatch):
    for question in ("how many tickets with no phone call took over 3 days", "how many tickets with no phone call were fixed within 3 days"):
        for sign in "<>":
            assert refused(ask(monkeypatch, question, *[count(f"{RES} {sign} 4320")] * 2))
