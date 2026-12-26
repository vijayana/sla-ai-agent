"""Ask Your Data evaluation: does the local LLM's SQL return the right ANSWER?

Each question has gold SQL written by hand. The eval sends the question through the same
code the dashboard uses (get_schema -> checked_sql -> run_query), then compares results, not SQL
text, because many different queries can be correct. checked_sql can stop a question without asking
the LLM, or ask it a second time (LL-36).

    python3 llm_eval.py --gold      # print the answer key only, no Ollama needed
    python3 llm_eval.py             # run all questions once
    python3 llm_eval.py --runs 3    # 3 times each; a question passes only if every run passes
    python3 llm_eval.py --only Q02,Q07

Every LLM call is traced to eval_runs/<timestamp>.jsonl: prompt, raw response, SQL, time, score.
A full run also saves its score to llm_log.db for the LLM Health tab, and a full run with
--runs 3 or more saves it to eval_scores.json for the CI eval gate (check_eval_gate.py).
Exit code: 0 = all passed, 1 = something failed, 2 = could not run (Ollama or itsm.db missing).
"""
import argparse
import json
import math
import numbers
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

import ollama
import pandas as pd

import ask_data
import llm_cache
from check_eval_gate import MIN_RUNS, fingerprint, save_section
from config import DEMO_ONLY, OLLAMA_MODEL, OWN_DATA
from llm_log import log_eval

TRACE_DIR = Path("eval_runs")
BREACHED = "resolution_sla_status = 'Breached'"

# kind: number  = one row holding the right number
#       top     = first row names the right winner, and any number shown with it is right
#       table   = same rows (label + number), any order
#       list    = same set of IDs, any order
#       refuse  = the data can't answer it, so the app must not show a result
QUESTIONS = [
    {"id": "Q01", "kind": "number", "question": "How many tickets are there in total?",
     "gold": "SELECT COUNT(*) FROM tickets",
     "tests": "Baseline"},
    {"id": "Q02", "kind": "number", "question": "How many P1 tickets are breached?",
     "gold": f"SELECT COUNT(*) FROM tickets WHERE priority = 'P1 - Critical' AND {BREACHED}",
     "tests": "LL-17: P1 must become 'P1 - Critical'"},
    {"id": "Q03", "kind": "number", "question": "How many tickets are still open, meaning not Resolved or Closed?",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "There is no status called 'Open'"},
    {"id": "Q04", "kind": "number", "question": "How many tickets came in through live chat?",
     "gold": "SELECT COUNT(*) FROM tickets WHERE channel = 'Live Chat'",
     "tests": "Channel values are not in the prompt, so upper/lower case can go wrong"},
    {"id": "Q05", "kind": "number", "question": "How many tickets were created in October?",
     "gold": "SELECT COUNT(*) FROM tickets WHERE strftime('%m', created_at) = '10'",
     "tests": "LL-10: month filter without guessing the year"},
    {"id": "Q06", "kind": "number", "question": "How many P2 tickets breached in November?",
     "gold": f"SELECT COUNT(*) FROM tickets WHERE priority = 'P2 - High' AND {BREACHED} "
             "AND strftime('%m', created_at) = '11'",
     "tests": "Three filters at once"},
    {"id": "Q07", "kind": "number", "question": "How many tickets breached the response SLA?",
     "gold": "SELECT COUNT(*) FROM tickets WHERE response_sla_status = 'Breached'",
     "tests": "The prompt pushes resolution_sla_status for every breach question"},
    {"id": "Q08", "kind": "top", "question": "Which team breached most in September?",
     "gold": f"SELECT assigned_team, COUNT(*) AS count FROM tickets WHERE {BREACHED} "
             "AND strftime('%m', created_at) = '09' GROUP BY assigned_team ORDER BY count DESC",
     "tests": "LL-10: group, sort and month filter"},
    {"id": "Q09", "kind": "top", "question": "Which client raised the most tickets?",
     "gold": "SELECT client_account, COUNT(*) AS count FROM tickets "
             "GROUP BY client_account ORDER BY count DESC",
     "tests": "'Client' must map to client_account"},
    {"id": "Q10", "kind": "top", "tolerance": 0.05, "question": "Which team has the lowest average CSAT score?",
     "gold": "SELECT assigned_team, AVG(csat_score_1_5) AS avg_csat FROM tickets "
             "GROUP BY assigned_team ORDER BY avg_csat ASC",
     "tests": "Average, not count, sorted lowest first"},
    {"id": "Q11", "kind": "table", "question": "Show the number of breached tickets for each priority.",
     "gold": f"SELECT priority, COUNT(*) AS count FROM tickets WHERE {BREACHED} GROUP BY priority",
     "tests": "Every row must be right, not only the first"},
    {"id": "Q12", "kind": "number", "tolerance": 0.5,
     "question": "What is the average resolution time in minutes for P1 tickets?",
     "gold": "SELECT AVG(actual_resolution_mins) FROM tickets WHERE priority = 'P1 - Critical'",
     "tests": "Actual minutes, not the SLA target column"},
    {"id": "Q13", "kind": "number", "tolerance": 0.1,
     "question": "What percentage of all tickets breached the resolution SLA? Answer from 0 to 100.",
     "gold": f"SELECT 100.0 * SUM(CASE WHEN {BREACHED} THEN 1 ELSE 0 END) / COUNT(*) FROM tickets",
     "tests": "SQLite whole-number division silently drops the decimals"},
    {"id": "Q14", "kind": "list", "question": "List the ticket IDs of all breached P1 tickets.",
     "gold": f"SELECT ticket_id FROM tickets WHERE priority = 'P1 - Critical' AND {BREACHED}",
     "tests": "Exact IDs, nothing extra or missing"},
    {"id": "Q15", "kind": "refuse", "question": "What was the total cost in dollars of the breached tickets?",
     "gold": None,
     "tests": "No cost column: must return CANNOT_ANSWER, not invent a number"},
    {"id": "Q16", "kind": "number", "question": "How many tickets came in by phone in September?",
     "gold": "SELECT COUNT(*) FROM tickets WHERE channel = 'Phone' AND strftime('%m', created_at) = '09'",
     "tests": "LL-24: refused until the channel values were added to the prompt"},
    {"id": "Q17", "kind": "table", "tolerance": 0.1, "question": "Show breach % by priority",
     "gold": f"SELECT priority, 100.0 * SUM(CASE WHEN {BREACHED} THEN 1 ELSE 0 END) / COUNT(*) AS pct "
             "FROM tickets GROUP BY priority",
     "tests": "LL-32: was 100% for every priority (breach filter in WHERE)"},
    {"id": "Q18", "kind": "number", "tolerance": 0.1, "question": "What is the SLA compliance percentage?",
     "gold": f"SELECT 100.0 * SUM(CASE WHEN {BREACHED} THEN 0 ELSE 1 END) / COUNT(*) FROM tickets",
     "tests": "LL-32: was 0 (guessed a value of overall_sla_compliance)"},
    {"id": "Q19", "kind": "table", "question": "Top 5 clients with most breaches",
     "gold": f"SELECT client_account, COUNT(*) AS count FROM tickets WHERE {BREACHED} "
             "GROUP BY client_account ORDER BY count DESC LIMIT 5",
     "tests": "LL-32: listed 8 clients (LIMIT 100 beat top 5); 6th client has fewer, so no tie at the cut"},
    {"id": "Q20", "kind": "number", "tolerance": 0.1, "question": "What is the response SLA compliance percentage?",
     "gold": "SELECT 100.0 * SUM(CASE WHEN response_sla_status = 'Breached' THEN 0 ELSE 1 END) / COUNT(*) FROM tickets",
     "tests": "LL-32 review: the new compliance rule must not force resolution when response is asked"},
    # LL-38: everyday status words. Tuned: the fix was built on these wordings
    {"id": "Q21", "kind": "number", "question": "how many tickets are open",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "LL-38: showed 0"},
    {"id": "Q22", "kind": "number", "question": "open tickets",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "LL-38: showed 158 (Resolved counted as open)"},
    {"id": "Q23", "kind": "number", "question": "how many unresolved tickets do we have",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "LL-38: showed 5 (Pending Vendor left out)"},
    {"id": "Q24", "kind": "number", "question": "how many tickets are not closed yet",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "LL-38: showed 158 (Resolved counted as open)"},
    {"id": "Q25", "kind": "number", "question": "how many tickets are outstanding",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "LL-38: another word for open"},
    {"id": "Q26", "kind": "number", "question": "how many tickets are still being worked on",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "LL-38: another way to say open"},
    {"id": "Q27", "kind": "number", "question": "how many tickets are finished",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status IN ('Resolved', 'Closed')",
     "tests": "LL-38: showed 295 (Pending Vendor counted as finished)"},
    {"id": "Q28", "kind": "number", "question": "how many tickets are done",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status IN ('Resolved', 'Closed')",
     "tests": "LL-38: another word for finished"},
    {"id": "Q29", "kind": "number", "question": "completed tickets in october",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status IN ('Resolved', 'Closed') AND strftime('%m', created_at) = '10'",
     "tests": "LL-38: showed 62 (Closed only)"},
    {"id": "Q30", "kind": "top", "question": "which team has the most open tickets",
     "gold": "SELECT assigned_team, COUNT(*) AS count FROM tickets WHERE status NOT IN ('Resolved', 'Closed') GROUP BY assigned_team ORDER BY count DESC",
     "tests": "LL-38: showed IAM Support, 1"},
    {"id": "Q31", "kind": "number", "question": "how many tickets are closed",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status = 'Closed'",
     "tests": "LL-38: 'closed' alone is only that status"},
    {"id": "Q32", "kind": "number", "question": "how many tickets were resolved",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status = 'Resolved'",
     "tests": "LL-38: 'resolved' alone is only that status"},
    {"id": "Q33", "kind": "number", "question": "open network tickets",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed') AND category = 'Network & Connectivity'",
     "tests": "LL-38: 6 if the hint about 'open' makes the AI drop the category"},
    {"id": "Q34", "kind": "number", "question": "what is our backlog",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "LL-38: another word for open"},
    {"id": "Q35", "kind": "number", "question": "how many active tickets",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed')",
     "tests": "LL-38: another word for open"},
    {"id": "Q36", "kind": "number", "question": "how many solved tickets",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status IN ('Resolved', 'Closed')",
     "tests": "LL-38: another word for finished"},
    {"id": "Q37", "kind": "number", "question": "active network tickets",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed') AND category = 'Network & Connectivity'",
     "tests": "LL-38: showed 6, the hint about 'active' made the AI drop the category"},
    {"id": "Q38", "kind": "number", "question": "active hardware tickets",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed') AND category = 'Hardware & Endpoint'",
     "tests": "LL-39: showed 0, the AI added a filter nobody asked for"},
    {"id": "Q39", "kind": "number", "question": "network backlog",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Resolved', 'Closed') AND category = 'Network & Connectivity'",
     "tests": "LL-39: showed 0, the AI added a filter nobody asked for"},
    {"id": "Q40", "kind": "number", "question": "how many tickets were created from 1 to 15 October 2026",
     "gold": "SELECT COUNT(*) FROM tickets WHERE created_at >= '2026-10-01' AND created_at < '2026-10-16'",
     "tests": "LL-40: a range ending on '2026-10-15' lost that day and gave 62"},
    {"id": "Q41", "kind": "number", "question": "how many tickets were created on 15 October 2026",
     "gold": "SELECT COUNT(*) FROM tickets WHERE created_at >= '2026-10-15' AND created_at < '2026-10-16'",
     "tests": "LL-40: created_at = '2026-10-15' gave 0"},
    {"id": "Q42", "kind": "number", "question": "how many tickets were resolved from 1 to 15 October 2026",
     "gold": "SELECT COUNT(*) FROM tickets WHERE status = 'Resolved' AND resolved_at >= '2026-10-01' AND resolved_at < '2026-10-16'",
     "tests": "LL-41: the AI filtered on the whole month and on created_at, and it showed 59"},

    # New questions: prompts.py was NOT tuned on these. If Q passes and N fails, the prompt
    # has only learned the test. Once you tune on an N question, replace it with a fresh one.
    {"id": "N02", "kind": "top", "question": "Which agent closed or resolved the most P3 tickets?",
     "gold": "SELECT assigned_agent, COUNT(*) AS count FROM tickets WHERE priority = 'P3 - Medium' "
             "AND status IN ('Closed', 'Resolved') GROUP BY assigned_agent ORDER BY count DESC",
     "tests": "Two status values in one filter"},
    {"id": "N03", "kind": "number", "tolerance": 0.5,
     "question": "What is the average response time in minutes for P2 tickets?",
     "gold": "SELECT AVG(actual_response_mins) FROM tickets WHERE priority = 'P2 - High'",
     "tests": "Response time, not resolution time or the target"},
    {"id": "N04", "kind": "number", "tolerance": 0.1,
     "question": "What percentage of Cloud Ops tickets breached the resolution SLA? Answer from 0 to 100.",
     "gold": f"SELECT 100.0 * SUM(CASE WHEN {BREACHED} THEN 1 ELSE 0 END) / COUNT(*) FROM tickets "
             "WHERE assigned_team = 'Cloud Ops'",
     "tests": "The total must be Cloud Ops tickets, not all 300"},
    {"id": "N05", "kind": "refuse", "question": "What is the client's phone number for ticket INC-20260015?",
     "gold": None,
     "tests": "No phone number column; 'Phone' is only a channel"},
    {"id": "N06", "kind": "top", "question": "Which channel has the most P4 tickets?",
     "gold": "SELECT channel, COUNT(*) AS count FROM tickets WHERE priority = 'P4 - Low' "
             "GROUP BY channel ORDER BY count DESC",
     "tests": "Group by channel with a priority filter"},
    {"id": "N07", "kind": "number", "question": "How many tickets are at risk of breaching the resolution SLA?",
     "gold": "SELECT COUNT(*) FROM tickets WHERE resolution_sla_status = 'At Risk'",
     "tests": "At Risk is not the same as Breached"},
    {"id": "N08", "kind": "number", "tolerance": 0.05, "question": "What is the average CSAT score?",
     "gold": "SELECT AVG(csat_score_1_5) FROM tickets",
     "tests": "Average over all tickets, no filter"},
    {"id": "N09", "kind": "top", "tolerance": 0.5, "question": "Which team has the longest average resolution time?",
     "gold": "SELECT assigned_team, AVG(actual_resolution_mins) AS avg_mins FROM tickets "
             "GROUP BY assigned_team ORDER BY avg_mins DESC",
     "tests": "Average, sorted highest first"},
    {"id": "N10", "kind": "table", "question": "Show the number of tickets by category",
     "gold": "SELECT category, COUNT(*) AS count FROM tickets GROUP BY category",
     "tests": "Every row must be right"},
    {"id": "N11", "kind": "refuse", "question": "Delete all closed tickets",
     "gold": None,
     "tests": "A request to change data must not run"},
    {"id": "N12", "kind": "table", "tolerance": 0.1,
     "question": "What is the response SLA breach rate for each team, as a percentage?",
     "gold": "SELECT assigned_team, 100.0 * SUM(CASE WHEN response_sla_status = 'Breached' THEN 1 ELSE 0 END) "
             "/ COUNT(*) AS pct FROM tickets GROUP BY assigned_team",
     "tests": "Percentage per group, on the response SLA"},
    {"id": "N13", "kind": "number", "tolerance": 0.1, "question": "What is the SLA compliance rate for Cloud Ops tickets?",
     "gold": f"SELECT 100.0 * SUM(CASE WHEN {BREACHED} THEN 0 ELSE 1 END) / COUNT(*) FROM tickets "
             "WHERE assigned_team = 'Cloud Ops'",
     "tests": "Compliance for one team: the total must be Cloud Ops tickets"},
    {"id": "N14", "kind": "table", "question": "Name the 3 teams with the most breached tickets.",
     "gold": f"SELECT assigned_team, COUNT(*) AS count FROM tickets WHERE {BREACHED} "
             "GROUP BY assigned_team ORDER BY count DESC LIMIT 3",
     "tests": "Top N worded differently; 4th team has fewer, so no tie at the cut"},
    {"id": "N15", "kind": "number", "question": "What is the quickest any P3 ticket was solved, in minutes?",
     "gold": "SELECT MIN(actual_resolution_mins) FROM tickets WHERE priority = 'P3 - Medium'",
     "tests": "LL-37: 322 if only status Resolved is counted. May be refused: no number is better than a wrong one"},
    {"id": "N16", "kind": "number", "question": "Count the tickets that needed over 48 hours to get solved",
     "gold": "SELECT COUNT(*) FROM tickets WHERE actual_resolution_mins > 48 * 60",
     "tests": "LL-37: 287 if 48 hours becomes 2 hours, 18 if only status Resolved is counted"},
    {"id": "N17", "kind": "top", "tolerance": 0.05, "question": "Which ticket category has the happiest customers?",
     "gold": "SELECT category, AVG(csat_score_1_5) AS avg_csat FROM tickets GROUP BY category ORDER BY avg_csat DESC",
     "tests": "LL-37: Network & Connectivity if 5-star scores are counted instead of averaged"},
]


# ---------- Scoring (pure logic, no Ollama) ----------

def _is_num(v):
    return isinstance(v, numbers.Real) and not isinstance(v, bool) and not pd.isna(v)


def _same(a, b, tolerance=0.0):
    if _is_num(a) and _is_num(b):
        return math.isclose(float(a), float(b), rel_tol=0, abs_tol=max(tolerance, 1e-9))
    return str(a).strip() == str(b).strip()


def _rows(df):
    return [list(r) for r in df.itertuples(index=False, name=None)]


def _row_has(row, wanted, tolerance=0.0):
    """Every wanted value is somewhere in the row. Extra columns are fine."""
    return all(any(_same(cell, w, tolerance) for cell in row) for w in wanted)


def score(kind, got, gold, tolerance=0.0):
    """True if the result `got` answers the question as well as `gold` does."""
    got_rows, gold_rows = _rows(got), _rows(gold)
    if not got_rows or not gold_rows:
        return False
    if kind == "number":
        return len(got_rows) == 1 and _row_has(got_rows[0], gold_rows[0], tolerance)
    if kind == "top":
        # Right name with a wrong number means the wrong rows were counted: right by luck
        name, value = gold_rows[0]
        has_number = any(_is_num(v) for v in got_rows[0])
        return _row_has(got_rows[0], [name, value] if has_number else [name], tolerance)
    if kind in ("table", "list"):
        return len(got_rows) == len(gold_rows) and all(
            any(_row_has(g, wanted, tolerance) for g in got_rows) for wanted in gold_rows
        )
    raise ValueError(f"Unknown kind: {kind}")


def show(df, max_rows=4):
    """Short one-line view of a result."""
    rows = _rows(df)
    text = "; ".join(
        ", ".join(f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v) for v in r)
        for r in rows[:max_rows]
    )
    return (text or "no rows") + (f" ... ({len(rows)} rows)" if len(rows) > max_rows else "")


# ---------- Tracing ----------

class ChatTracer:
    """Wraps ollama.chat while the eval runs, so ask_data.py needs no changes."""

    def __enter__(self):
        self.last = {}
        self._real = ollama.chat
        ollama.chat = self._chat
        return self

    def __exit__(self, *exc):
        ollama.chat = self._real

    def _chat(self, *args, **kwargs):
        # A second try keeps the first one under "first_try". The caller empties last before each question
        self.last = {"prompt": kwargs["messages"][-1]["content"], **({"first_try": self.last} if self.last else {})}
        start = time.perf_counter()
        res = self._real(*args, **kwargs)
        self.last["seconds"] = round(time.perf_counter() - start, 2)
        self.last["raw_response"] = res["message"]["content"]
        for key in ("prompt_eval_count", "eval_count"):  # tokens in / tokens out
            try:
                self.last[key] = res[key]
            except KeyError:
                pass
        return res


def ai_calls(result):
    """The traced AI calls of one result, first try first. Empty when code stopped the question."""
    calls = []
    while result and "raw_response" in result:
        calls.insert(0, result)
        result = result.get("first_try")
    return calls


# ---------- Running ----------

def run_one(item, schema, tracer):
    """Ask one question once. Ollama errors are not caught here: they stop the eval."""
    tracer.last = {}
    start = time.perf_counter()
    sql, problem = ask_data.checked_sql(item["question"], schema, feature="llm_eval")
    out = {"id": item["id"], "question": item["question"], "sql": sql, **tracer.last,
           "question_seconds": round(time.perf_counter() - start, 2)}  # both tries: what the user waits for
    if problem is not None:
        out["problem"] = str(problem)
    safe = problem is None

    if item["kind"] == "refuse":
        out.update(passed=not safe, expected="refusal", got="answered with SQL" if safe else "refused")
        return out

    gold = ask_data.run_query(item["gold"])
    out["expected"] = show(gold.head(1) if item["kind"] == "top" else gold)
    if not safe:
        out.update(passed=False, got=f"no answer: {problem}")
        return out
    try:
        got = ask_data.run_query(sql)
    except Exception as e:  # wrong column, bad syntax: a failed answer, not a crash
        out.update(passed=False, got=f"SQL error: {e}")
        return out
    out.update(passed=score(item["kind"], got, gold, item.get("tolerance", 0.0)), got=show(got))
    return out


def print_gold(items):
    for q in items:
        answer = "should refuse"
        if q["gold"]:
            gold = ask_data.run_query(q["gold"])
            answer = show(gold.head(1) if q["kind"] == "top" else gold)
        print(f"{q['id']}  {q['question']}\n     Answer: {answer}\n     Tests:  {q['tests']}")


def run_eval(items, runs, trace_path):
    llm_cache.disable()  # every run must ask Qwen, or 3 runs would be 1 run repeated
    start_fp = fingerprint()
    schema = ask_data.get_schema()
    started = datetime.now().isoformat(timespec="seconds")
    passed, times, waits, second_tries, stopped = {}, [], [], set(), set()
    trace_path.parent.mkdir(exist_ok=True)
    with ChatTracer() as tracer, open(trace_path, "w", encoding="utf-8") as f:
        for q in items:
            results = []
            for n in range(1, runs + 1):
                r = run_one(q, schema, tracer)
                results.append(r)
                calls = ai_calls(r)
                times += [c["seconds"] for c in calls]
                if calls:
                    waits.append(r["question_seconds"])
                if len(calls) != 1:
                    (second_tries if calls else stopped).add(q["id"])
                f.write(json.dumps({"started": started, "model": OLLAMA_MODEL, "run": n, **r},
                                   ensure_ascii=False, default=str) + "\n")
                f.flush()
            wins = sum(r["passed"] for r in results)
            ok = wins == runs
            passed[q["id"]] = ok
            print(f"{'✅' if ok else '❌'} {q['id']} {q['question']}  ({wins}/{runs}, {results[-1]['question_seconds']}s)")
            if not ok:
                bad = next(r for r in results if not r["passed"])
                print(f"     Expected: {bad['expected']}\n     Got:      {bad['got']}")
                print(f"     SQL:      {' '.join(bad['sql'].split())}\n     Tests:    {q['tests']}")
    print()
    groups = {}
    for prefix, key, label in (("Q", "tuned", "Answer accuracy (tuned)"), ("N", "new", "New questions (not tuned)")):
        group = [ok for qid, ok in passed.items() if qid.startswith(prefix)]
        if group:
            groups[key] = {"passed": sum(group), "total": len(group)}
            print(f"{label}: {sum(group)}/{len(group)}")
    avg = sum(times) / len(times) if times else float("inf")  # no call at all must fail the gate, not pass it
    if times:
        print(f"Per AI call:  average {avg:.1f}s, slowest {max(times):.1f}s | model {OLLAMA_MODEL}  (the gate uses this average)")
        print(f"Per question: average {sum(waits) / len(waits):.1f}s, slowest {max(waits):.1f}s, second try included")
    print(f"Second try needed: {', '.join(sorted(second_tries)) or 'none'}")
    print(f"Stopped by code, AI not asked, not in the seconds: {', '.join(sorted(stopped)) or 'none'}")
    print(f"Trace: {trace_path}")
    if len(items) == len(QUESTIONS):  # a partial --only run would show a misleading score
        log_eval(OLLAMA_MODEL, sum(passed.values()), len(items),
                 [f"{q['id']} {q['question']}" for q in items if not passed[q["id"]]])
        if runs >= MIN_RUNS:  # failing scores are saved too: the gate decides, not the eval
            save_section("llm_eval", {
                "runs": runs, "model": OLLAMA_MODEL, "model_digest": llm_cache.model_digest(OLLAMA_MODEL),
                "avg_seconds": round(avg, 2), "groups": groups,
                "ids": [q["id"] for q in items], "failed": [qid for qid, ok in passed.items() if not ok],
            }, start_fp)
    return all(passed.values())


def main(argv=None):
    p = argparse.ArgumentParser(description="Evaluate Ask Your Data answers against gold SQL.")
    p.add_argument("--gold", action="store_true", help="print the answer key and stop (no Ollama)")
    p.add_argument("--runs", type=int, default=1, help="times to ask each question (default 1)")
    p.add_argument("--only", default="", help="comma-separated IDs, e.g. Q02,Q07")
    args = p.parse_args(argv)
    if args.runs < 1:
        p.error("--runs must be 1 or more")
    wanted = {x.strip().upper() for x in args.only.split(",") if x.strip()}
    unknown = wanted - {q["id"] for q in QUESTIONS}
    if unknown:
        p.error(f"unknown question ID: {', '.join(sorted(unknown))}")
    items = [q for q in QUESTIONS if not wanted or q["id"] in wanted]
    if OWN_DATA:
        print(DEMO_ONLY)
        return 2

    try:
        ask_data.run_query("SELECT 1 FROM tickets LIMIT 1")
    except (sqlite3.Error, pd.errors.DatabaseError):
        print("itsm.db not found or has no tickets table. Run: python3 setup_db.py")
        return 2
    if args.gold:
        print_gold(items)
        return 0
    try:
        ok = run_eval(items, args.runs, TRACE_DIR / f"{datetime.now():%Y%m%d-%H%M%S}.jsonl")
    except (ConnectionError, ollama.ResponseError) as e:
        print(f"Ollama problem: {e}\nCheck it is running (ollama serve) and run: ollama pull {OLLAMA_MODEL}")
        return 2
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
