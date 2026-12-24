"""Throwaway LL-32 experiment: which prompt wording fixes Q06 without breaking anything? Not for main.
Asks every question once per wording (temperature 0). Saves nothing in the project."""
import tempfile
from pathlib import Path

import ask_data
import llm_cache
import llm_log
from llm_eval import BREACHED, QUESTIONS, ChatTracer, run_one

BASE = ask_data.TEXT_TO_SQL_SYSTEM


def swap(text, *pairs):
    for a, b in pairs:
        assert text.count(a) == 1, a
        text = text.replace(a, b)
    return text


LIMIT = ("- If the question asks for the top N (e.g. 'top 5'), use LIMIT N. Otherwise add LIMIT 100\n",
         "- Always add LIMIT 100, but if the question asks for the top N (e.g. 'top 5'), use LIMIT N\n")
REFUSE = ("- If column missing, return: CANNOT_ANSWER\n",
          "- Return CANNOT_ANSWER only if no column in the schema holds what the question asks for. "
          "Several filters in one question are fine: join them with AND\n")
COUNT = ("SELECT COUNT(*) AS count FROM tickets WHERE ... with no GROUP BY",
         "SELECT COUNT(*) AS count FROM tickets WHERE ... with no GROUP BY. Join several filters with AND")
RESPONSE = (" If the question says response SLA, use response_sla_status in it.", "")

VARIANTS = {
    "A current": BASE,
    "B refuse rule": swap(BASE, REFUSE),
    "C count rule": swap(BASE, COUNT),
    "D old limit wording": swap(BASE, LIMIT),
    "E limit + refuse": swap(BASE, LIMIT, REFUSE),
    "F limit + count": swap(BASE, LIMIT, COUNT),
    "G no response clause": swap(BASE, RESPONSE),
}

# Same kind as Q06 (three filters), never seen by the prompt: does the fix hold in general?
PROBES = [
    {"id": "X1", "kind": "number", "question": "How many P3 tickets breached in October?",
     "gold": f"SELECT COUNT(*) FROM tickets WHERE {BREACHED} AND priority LIKE 'P3%' AND strftime('%m', created_at) = '10'"},
    {"id": "X2", "kind": "number", "question": "How many IAM Support tickets breached in September?",
     "gold": f"SELECT COUNT(*) FROM tickets WHERE {BREACHED} AND assigned_team = 'IAM Support' "
             "AND strftime('%m', created_at) = '09'"},
    {"id": "X3", "kind": "number", "question": "How many P4 tickets from Email were closed in November?",
     "gold": "SELECT COUNT(*) FROM tickets WHERE priority LIKE 'P4%' AND channel = 'Email' AND status = 'Closed' "
             "AND strftime('%m', created_at) = '11'"},
    {"id": "X4", "kind": "refuse", "question": "What is the age of the customer who raised the most tickets?", "gold": None},
]

if __name__ == "__main__":
    llm_cache.disable()
    items = QUESTIONS + PROBES
    schema = ask_data.get_schema()
    lines = []
    with tempfile.TemporaryDirectory() as tmp, ChatTracer() as tracer:
        llm_log.LOG_DB = Path(tmp) / "log.db"  # keeps the experiment out of LLM Health
        for name, prompt in VARIANTS.items():
            ask_data.TEXT_TO_SQL_SYSTEM = prompt
            failed = []
            for q in items:
                r = run_one(q, schema, tracer)
                if not r["passed"]:
                    failed.append(f"     {q['id']} expected {r['expected']}, got {r['got']}\n        {' '.join(r['sql'].split())[:230]}")
            lines.append(f"{'✅' if not failed else '❌'} {name}: {len(items) - len(failed)}/{len(items)}")
            print(lines[-1], *failed, sep="\n", flush=True)
    print("\nSUMMARY", *lines, sep="\n")
