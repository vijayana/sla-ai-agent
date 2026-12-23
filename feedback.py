"""Wrong-answer reports from Ask Your Data, kept in feedback.db (in SLA_DATA_DIR, git-ignored by *.db).

A report holds the question, the SQL the app ran, an optional note, the app version and the date.
Nothing here feeds a prompt. review_feedback.py turns a report into a draft eval question,
which a person finishes by hand (correct SQL, no private data) before it goes into llm_eval.py.
"""
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from config import APP_VERSION, data_path

FEEDBACK_DB = data_path("feedback.db")

_TABLE = """CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, version TEXT, question TEXT NOT NULL,
    sql TEXT, note TEXT, status TEXT NOT NULL DEFAULT 'open', done_at TEXT)"""


def _connect():
    conn = sqlite3.connect(FEEDBACK_DB, timeout=2)
    conn.row_factory = sqlite3.Row
    conn.execute(_TABLE)
    return conn


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def report(question, sql, note="", version=APP_VERSION):
    """Save one report. Returns its id."""
    with closing(_connect()) as conn, conn:
        cur = conn.execute("INSERT INTO reports (created_at, version, question, sql, note) VALUES (?, ?, ?, ?, ?)",
                           (_now(), version, question, sql, (note or "").strip()))
        return cur.lastrowid


def get(report_id):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    return dict(row) if row else None


def open_reports():
    with closing(_connect()) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM reports WHERE status = 'open' ORDER BY id")]


def mark_done(report_id):
    """True if an open report was closed."""
    with closing(_connect()) as conn, conn:
        return conn.execute("UPDATE reports SET status = 'done', done_at = ? WHERE id = ? AND status = 'open'",
                            (_now(), report_id)).rowcount == 1
