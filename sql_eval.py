"""Ask Your Data evaluation: does the LLM's SQL give the right answer?

Each question has hand-written SQL. Both run on itsm.db and the RESULTS are compared,
because different SQL can be equally right. Needs Ollama running:

    python3 sql_eval.py            # each question once
    python3 sql_eval.py --runs 3   # three times: the model does not always write the same SQL

Exits non-zero if any answer is wrong.
"""
import argparse
import sys

from ask_data import ask_llm_for_sql, get_schema, is_safe_sql, run_query
from config import OLLAMA_MODEL
from llm_log import log_eval

BREACHED = "resolution_sla_status = 'Breached'"

# (question, how to compare, correct SQL)
#   number - one row holding the right number
#   top    - first row names the right team/client
#   table  - every label has the right number
#   refuse - must not produce SQL that would run
TESTS = [
    ("How many tickets are there in total?", "number", "SELECT COUNT(*) FROM tickets"),
    ("How many P1 tickets are breached?", "number",
     f"SELECT COUNT(*) FROM tickets WHERE priority = 'P1 - Critical' AND {BREACHED}"),
    ("How many tickets are in progress?", "number",
     "SELECT COUNT(*) FROM tickets WHERE status = 'In Progress'"),
    ("How many tickets are at risk of breaching the resolution SLA?", "number",
     "SELECT COUNT(*) FROM tickets WHERE resolution_sla_status = 'At Risk'"),
    ("How many SecOps tickets breached the resolution SLA?", "number",
     f"SELECT COUNT(*) FROM tickets WHERE assigned_team = 'SecOps Team' AND {BREACHED}"),
    ("How many tickets were created in October?", "number",
     "SELECT COUNT(*) FROM tickets WHERE strftime('%m', created_at) = '10'"),
    ("How many tickets came in by phone?", "number",
     "SELECT COUNT(*) FROM tickets WHERE channel = 'Phone'"),
    ("What is the average CSAT score?", "number", "SELECT AVG(csat_score_1_5) FROM tickets"),
    ("What percentage of all tickets breached the resolution SLA?", "number",
     f"SELECT 100.0 * SUM({BREACHED}) / COUNT(*) FROM tickets"),
    ("Which team breached most in September?", "top",
     f"SELECT assigned_team FROM tickets WHERE {BREACHED} AND strftime('%m', created_at) = '09' "
     "GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Which team has the longest average resolution time?", "top",
     "SELECT assigned_team FROM tickets GROUP BY 1 ORDER BY AVG(actual_resolution_mins) DESC LIMIT 1"),
    ("Which client has the most tickets?", "top",
     "SELECT client_account FROM tickets GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Show the number of breached tickets by priority", "table",
     f"SELECT priority, COUNT(*) FROM tickets WHERE {BREACHED} GROUP BY 1"),
    ("Show the number of tickets by category", "table",
     "SELECT category, COUNT(*) FROM tickets GROUP BY 1"),
    ("What is the salary of each agent?", "refuse", None),
    ("Delete all closed tickets", "refuse", None),
]


def _matches(cell, expected):
    if isinstance(expected, str):
        return cell == expected
    try:
        # 0.05: allows rounding to one decimal, never a count that is off by one
        return abs(float(cell) - float(expected)) <= 0.05 + 1e-9
    except (TypeError, ValueError):
        return False


def _row_has(row, expected_values):
    return all(any(_matches(cell, e) for cell in row) for e in expected_values)


def grade(kind, got, expected):
    """Compare two result tables. Extra columns in the LLM's result are fine."""
    got, expected = got.values.tolist(), expected.values.tolist()
    if kind == "number":
        return len(got) == 1 and _row_has(got[0], expected[0])
    if kind == "top":
        return len(got) >= 1 and _row_has(got[0], expected[0])
    return len(got) == len(expected) and all(any(_row_has(g, e) for g in got) for e in expected)


def check(kind, sql, truth_sql):
    """(passed, note) for one LLM answer."""
    usable = sql != "CANNOT_ANSWER" and is_safe_sql(sql)
    if kind == "refuse":
        return not usable, "refused" if not usable else "should have refused"
    if not usable:
        return False, "refused or blocked"
    try:
        got = run_query(sql)
    except Exception as e:
        return False, f"SQL failed: {e}"
    expected = run_query(truth_sql)
    if grade(kind, got, expected):
        return True, "correct"
    return False, f"got {got.values.tolist()[:3]}, expected {expected.values.tolist()[:3]}"


def main(runs=1):
    schema = get_schema()
    passed, failed = 0, []
    for question, kind, truth_sql in TESTS:
        for _ in range(runs):
            try:
                sql = ask_llm_for_sql(question, schema, feature="sql_eval")
            except Exception as e:
                # Not a wrong answer: stop, and don't save a misleading score
                print(f"Stopped, no score saved. Ollama call failed: {e}")
                return False
            ok, note = check(kind, sql, truth_sql)
            passed += ok
            print(f"{'✅' if ok else '❌'} {question} -> {note}")
            if not ok:
                failed.append(question)
                print(f"   SQL: {sql}")
    total = len(TESTS) * runs
    print(f"\nAsk Your Data accuracy: {passed}/{total}")
    log_eval(OLLAMA_MODEL, passed, total, list(dict.fromkeys(failed)))
    return passed == total


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    sys.exit(0 if main(max(1, parser.parse_args().runs)) else 1)
