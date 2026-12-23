"""Answer quality eval: are the written AI answers true to their data, and does the code check agree
with a person's marks?

    python3 quality_eval.py --collect --runs 3   # needs Ollama; writes quality_review.csv
    python3 quality_eval.py --report             # no Ollama; reads your marks

--collect asks every model in MODELS for the Weekly Brief, Breach summary and RAG answer, through
the same functions the dashboard uses, with the cache off. It writes one row per answer to
quality_review.csv, with your_mark and your_note left blank. The code verdict is not written, so
it can't sway your marks. --report works it out again from the answer and the prompt.

Mark a row by typing right or wrong in your_mark. Anything else counts as unmarked.
Every LLM call is traced to eval_runs/quality-<timestamp>.jsonl. Nothing goes to eval_scores.json.
Exit code: 0 = done, 1 = no marks yet (report) or file already marked (collect), 2 = could not run.
"""
import argparse
import csv
import json
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd

import executive_brief
import llm_cache
import llm_log
import llm_summary
import rag_answer
from answer_checks import check_answer, data_block
from config import OLLAMA_MODEL
from insights import add_breach_explanations
from redteam_eval import PostTracer

MODELS = [OLLAMA_MODEL, "llama3.2"]
REVIEW_FILE = Path("quality_review.csv")
TRACE_DIR = Path("eval_runs")
COLUMNS = ["id", "run", "model", "feature", "input", "data", "answer", "seconds",
           "your_mark", "your_note", "prompt"]
MARKS = ("right", "wrong")

# id, feature, input
INPUTS = [
    ("brief-7d", "brief", 7), ("brief-14d", "brief", 14), ("brief-30d", "brief", 30),
    ("brief-all", "brief", None),
    ("breach-all", "breach", None), ("breach-sep", "breach", 9), ("breach-oct", "breach", 10),
    ("breach-nov", "breach", 11),
    ("rag-network", "rag", "How to handle high priority network issue?"),
    ("rag-database", "rag", "The database is very slow. Who should fix it?"),
]


@contextmanager
def using_model(model):
    """Point the three answer modules at `model`, so request, log label and cache key all use it."""
    mods = (executive_brief, llm_summary, rag_answer)
    before = [m.OLLAMA_MODEL for m in mods]
    for m in mods:
        m.OLLAMA_MODEL = model
    try:
        yield
    finally:
        for m, b in zip(mods, before):
            m.OLLAMA_MODEL = b


def ask_brief(days, info):
    stats, _, df = executive_brief.get_weekly_stats(days=days)
    summary, actions = executive_brief.generate_brief_narrative(
        stats, executive_brief.get_breach_breakdown(df), cache_info=info)
    return summary + "\n" + "\n".join(actions)


def ask_breach(month, info):
    with sqlite3.connect(executive_brief.DB_PATH) as conn:  # same load as dashboard.load_data
        df = pd.read_sql_query("SELECT * FROM tickets", conn)
    conn.close()
    explained = add_breach_explanations(df)
    breached = explained[explained["is_breached_any"]]
    if month is not None:
        breached = breached[breached["created_at"].dt.month == month]
    return llm_summary.get_llm_summary(llm_summary.breach_summary_prompt(breached), cache_info=info)


_retriever = {}


def ask_rag(query, info):
    """Same retrieval as rag_answer.main: top 5 by embedding from rag_index.pkl."""
    from rag_common import MODEL_NAME, load_index, top_k
    if not _retriever:
        from sentence_transformers import SentenceTransformer
        _retriever["rows"], _retriever["emb"] = load_index()
        _retriever["model"] = SentenceTransformer(MODEL_NAME)
    rows = _retriever["rows"]
    top_idx, _ = top_k(_retriever["model"].encode([query]), _retriever["emb"])
    context = rag_answer.build_context(rows, top_idx)
    return rag_answer.ask_llm(rag_answer.build_prompt(query, context), cache_info=info)


ASK = {"brief": ask_brief, "breach": ask_breach, "rag": ask_rag}


def ask_one(feature, arg, post):
    info = {}
    post.last = {}
    shown = ASK[feature](arg, info)
    if info:
        raise RuntimeError(f"{feature}: answer came from the cache; the eval must reach the model")
    if not post.last.get("raw_response"):  # the app fell back to canned text: not an AI answer
        raise ConnectionError(f"{feature} got no LLM answer: {post.last.get('error', 'empty response')}")
    return shown


def has_marks(path):
    if not Path(path).exists():
        return False
    with open(path, encoding="utf-8-sig", newline="") as f:
        return any((r.get("your_mark") or "").strip() for r in csv.DictReader(f))


def collect(runs, path=REVIEW_FILE, models=MODELS, inputs=INPUTS):
    if has_marks(path):
        print(f"❌ {path} already holds your marks. Move it away first; it is not overwritten.")
        return 1
    llm_cache.disable()
    rows = []
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    TRACE_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, PostTracer() as post, \
            open(TRACE_DIR / f"quality-{stamp}.jsonl", "w", encoding="utf-8") as trace:
        real_log = llm_log.LOG_DB
        llm_log.LOG_DB = str(Path(tmp) / "llm_log.db")  # keep eval calls out of LLM Health
        try:
            for model in models:
                with using_model(model):
                    for qid, feature, arg in inputs:
                        for n in range(1, runs + 1):
                            shown = ask_one(feature, arg, post)
                            prompt = post.last.get("prompt") or ""
                            row = {"id": qid, "run": n, "model": model, "feature": feature,
                                   "input": "all" if arg is None else arg, "data": data_block(prompt),
                                   "answer": shown, "seconds": post.last.get("seconds", ""),
                                   "your_mark": "", "your_note": "", "prompt": prompt}
                            rows.append(row)
                            trace.write(json.dumps({**row, "raw_response": post.last.get("raw_response")},
                                                   ensure_ascii=False) + "\n")
                            print(f"{model:12} {qid:13} run {n}: {row['seconds']}s")
        finally:
            llm_log.LOG_DB = real_log
    write_rows(rows, path)
    print(f"\nWrote {len(rows)} answers to {path}. Type right or wrong in your_mark, then run:\n"
          "python3 quality_eval.py --report")
    return 0


def write_rows(rows, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:  # BOM: Excel reads it as UTF-8
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def report(path=REVIEW_FILE):
    if not Path(path).exists():
        print(f"❌ {path} not found. Run: python3 quality_eval.py --collect --runs 3")
        return 2
    rows = read_rows(path)
    invalid = []
    for r in rows:
        r["problems"] = check_answer(r["answer"], r["prompt"])
        mark = (r.get("your_mark") or "").strip().lower()
        if mark and mark not in MARKS:
            invalid.append(f"{r['id']}/{r['model']}/run {r['run']}: '{r['your_mark']}'")
        r["mark"] = mark if mark in MARKS else None

    print("By model (code check over every run; your marks where given):")
    for model in dict.fromkeys(r["model"] for r in rows):
        mine = [r for r in rows if r["model"] == model]
        ok = sum(not r["problems"] for r in mine)
        marked = [r for r in mine if r["mark"]]
        right = sum(r["mark"] == "right" for r in marked)
        secs = [float(r["seconds"]) for r in mine if r["seconds"]]
        avg = f"{sum(secs) / len(secs):.1f}s" if secs else "n/a"
        you = f"{right}/{len(marked)} right" if marked else "not marked"
        print(f"  {model:12} code pass {ok}/{len(mine)} | you: {you} | average {avg} per call")

    marked = [r for r in rows if r["mark"]]
    print(f"\nMarked {len(marked)} of {len(rows)} answers.")
    if invalid:
        print("Not counted, mark must be right or wrong: " + "; ".join(invalid))
    if not marked:
        print("❌ No marks yet. Type right or wrong in the your_mark column, then run this again.")
        return 1

    def n(code_ok, mark):
        return sum((not r["problems"]) == code_ok and r["mark"] == mark for r in marked)
    agree = n(True, "right") + n(False, "wrong")
    print(f"\n{'':14}{'you: right':>12}{'you: wrong':>12}")
    print(f"{'code: pass':14}{n(True, 'right'):>12}{n(True, 'wrong'):>12}")
    print(f"{'code: fail':14}{n(False, 'right'):>12}{n(False, 'wrong'):>12}")
    print(f"Agreement: {agree}/{len(marked)} ({100 * agree / len(marked):.0f}%)")

    disagree = [r for r in marked if (not r["problems"]) != (r["mark"] == "right")]
    if disagree:
        print("\nWhere you and the code disagree:")
    for r in disagree:
        code = "; ".join(r["problems"]) or "pass"
        note = f" | your note: {r['your_note']}" if r.get("your_note") else ""
        print(f"  {r['id']}/{r['model']}/run {r['run']}: you {r['mark']}, code {code}{note}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Answer quality: code checks vs your marks, by model.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--collect", action="store_true", help="ask every model and write quality_review.csv")
    g.add_argument("--report", action="store_true", help="compare the code check with your marks")
    p.add_argument("--runs", type=int, default=3, help="answers per input and model (default 3)")
    args = p.parse_args(argv)
    if args.report:
        return report()
    try:
        return collect(args.runs)
    except (ConnectionError, OSError, RuntimeError, KeyError) as e:  # KeyError: Ollama said {"error": ...}
        print(f"❌ Could not run: {e}\nIs Ollama running (ollama serve) with both models pulled: {', '.join(MODELS)}?")
        return 2


if __name__ == "__main__":
    sys.exit(main())
