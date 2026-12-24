"""LLM call log: how long each Ollama call took, how many tokens it used, and whether it failed.

Kept in its own file (llm_log.db in SLA_DATA_DIR, git-ignored by *.db), not itsm.db: Ask Your Data shows the
LLM every table in itsm.db, and rebuilding itsm.db should not touch the log.
Prompts and answers are stored locally only.
"""
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timezone

import pandas as pd

from config import data_path

LOG_DB = data_path("llm_log.db")

_TABLES = """
CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY, ts TEXT, feature TEXT, model TEXT, latency_ms REAL,
    prompt_tokens INTEGER, output_tokens INTEGER, ok INTEGER, error TEXT,
    prompt TEXT, response TEXT
);
CREATE TABLE IF NOT EXISTS cache_hits (
    id INTEGER PRIMARY KEY, ts TEXT, feature TEXT
);
CREATE TABLE IF NOT EXISTS eval_runs (
    id INTEGER PRIMARY KEY, ts TEXT, model TEXT, passed INTEGER, total INTEGER, failed_questions TEXT
);
"""


def _insert(table, row):
    """Write one row. A logging problem must never break the app, so it only warns."""
    row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), **row}
    cols, marks = ", ".join(row), ", ".join("?" * len(row))
    try:
        with closing(sqlite3.connect(LOG_DB, timeout=2)) as conn, conn:
            conn.executescript(_TABLES)
            conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(row.values()))
    except sqlite3.Error as e:
        print(f"LLM log not written: {e}", file=sys.stderr)


class LLMCall:
    """Times one call. Exceptions are logged, then passed on, so existing fallbacks still run.

    with LLMCall("weekly_brief", OLLAMA_MODEL, prompt) as call:
        data = requests.post(...).json()
        call.done(data)
    """

    def __init__(self, feature, model, prompt):
        self.row = {"feature": feature, "model": model, "prompt": prompt, "ok": 0,
                    "error": "No response recorded"}

    def __enter__(self):
        self.start = time.perf_counter()
        return self

    def done(self, data):
        """data: Ollama's reply from /api/generate ('response') or chat ('message')."""
        text = data.get("response") or (data.get("message") or {}).get("content") or ""
        # Ollama reports problems such as a missing model as {"error": ...}, without an exception
        error = data.get("error") or (None if text.strip() else "Empty response")
        self.row.update(ok=0 if error else 1, error=error, response=text,
                        prompt_tokens=data.get("prompt_eval_count"), output_tokens=data.get("eval_count"))

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.row.update(ok=0, error=f"{exc_type.__name__}: {exc}")
        self.row["latency_ms"] = round((time.perf_counter() - self.start) * 1000, 1)
        _insert("llm_calls", self.row)
        return False


def log_cache_hit(feature):
    """A saved answer was shown. Kept apart from llm_calls, so hits don't make Qwen look fast."""
    _insert("cache_hits", {"feature": feature})


def log_eval(model, passed, total, failed_questions):
    _insert("eval_runs", {"model": model, "passed": passed, "total": total,
                          "failed_questions": "\n".join(failed_questions)})


def _load(table, tz=None):
    """The table, with ts shown in tz (None = this machine's time zone). It is stored in UTC."""
    with closing(sqlite3.connect(LOG_DB)) as conn:
        conn.executescript(_TABLES)
        df = pd.read_sql_query(f"SELECT * FROM {table} ORDER BY id", conn)
    df["ts"] = [datetime.fromisoformat(t).astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") for t in df["ts"]]
    return df


def load_calls(tz=None):
    return _load("llm_calls", tz)


def load_evals(tz=None):
    return _load("eval_runs", tz)


def load_cache_hits():
    return _load("cache_hits")


def response_seconds(calls):
    """Seconds per successful call that reached Ollama. A real reply always has a token count;
    a row without one was logged from a fake reply (0 ms), so it says nothing about speed."""
    return calls.loc[(calls["ok"] == 1) & calls["output_tokens"].notna(), "latency_ms"] / 1000


def summarize(calls):
    """Per feature: calls, error %, median and p95 seconds, average output tokens.

    Latency covers successful calls only; a refused connection fails in milliseconds
    and would make the model look fast.
    """
    rows = []
    for feature, g in calls.groupby("feature"):
        secs = response_seconds(g)
        rows.append({
            "Feature": feature,
            "Calls": len(g),
            "Error %": round((g["ok"] == 0).mean() * 100, 1),
            "Median secs": round(secs.median(), 1),
            "P95 secs": round(secs.quantile(0.95), 1),
            "Avg output tokens": round(pd.to_numeric(g["output_tokens"]).mean(), 0),
        })
    return pd.DataFrame(rows)
