"""Saved LLM answers, so asking the same thing twice doesn't wait for Qwen twice.

Kept in its own file, llm_cache.db (git-ignored by *.db), apart from itsm.db and llm_log.db.

- Key: SHA-256 of model name, Ollama model digest, options and the FULL prompt. The prompt
  holds the ticket data and the question, so new data, a re-pulled model or a different
  question ("P1" vs "P2") always gives a new key. No fuzzy matching.
- Stored: key, response, feature, date. Never the prompt.
- Entries expire after 7 days; at most MAX_ENTRIES are kept.
- OFF by default. Only the dashboard and the rag_answer.py command line call enable():
  the evals must always call Qwen, or 3 runs would be 1 run repeated.
- Callers decide what is worth saving (no errors, empty answers, fallbacks, unsafe SQL, or SQL
  that has not run successfully).
- If anything here fails, it warns and acts as a miss: the app carries on without it.
"""
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone

import ollama

from config import data_path
from llm_log import log_cache_hit

CACHE_DB = data_path("llm_cache.db")
MAX_AGE = timedelta(days=7)
MAX_ENTRIES = 500
ENABLED = False

_TABLE = """CREATE TABLE IF NOT EXISTS answers (
    key TEXT PRIMARY KEY, response TEXT NOT NULL, feature TEXT, saved_at TEXT NOT NULL)"""


def enable():
    global ENABLED
    ENABLED = True


def disable():
    global ENABLED
    ENABLED = False


def model_digest(model):
    """Ollama's digest for a model: the same name can be re-pulled as different weights."""
    for m in ollama.list().models:
        if m.model == model:
            return m.digest
    return None


def _now():
    return datetime.now(timezone.utc)


def _key(model, options, prompt):
    digest = model_digest(model)
    if not digest:
        raise LookupError(f"no Ollama digest for {model}")
    blob = json.dumps({"model": model, "digest": digest, "options": options, "prompt": prompt},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _connect():
    conn = sqlite3.connect(CACHE_DB, timeout=2)
    conn.execute(_TABLE)
    return conn


def _warn(e):
    print(f"LLM cache skipped: {type(e).__name__}: {e}", file=sys.stderr)


def lookup(feature, model, options, prompt, refresh=False, cache_info=None):
    """The saved response, or None. refresh=True skips the lookup (Generate again).
    On a hit, cache_info["saved_at"] gets the ISO date it was saved, and the hit is logged."""
    if not ENABLED or refresh:
        return None
    try:
        key = _key(model, options, prompt)
        with closing(_connect()) as conn, conn:
            conn.execute("DELETE FROM answers WHERE saved_at < ?", ((_now() - MAX_AGE).isoformat(timespec="seconds"),))
            row = conn.execute("SELECT response, saved_at FROM answers WHERE key = ?", (key,)).fetchone()
    except Exception as e:  # cache is optional: any failure is a miss
        _warn(e)
        return None
    if row is None:
        return None
    if cache_info is not None:
        cache_info["saved_at"] = row[1]
    log_cache_hit(feature)
    return row[0]


def save(feature, model, options, prompt, response):
    """Save a good response. Callers only pass answers that are not errors, fallbacks or unsafe."""
    if not ENABLED or not isinstance(response, str) or not response.strip():
        return
    try:
        key = _key(model, options, prompt)
        with closing(_connect()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO answers (key, response, feature, saved_at) VALUES (?, ?, ?, ?)",
                         (key, response, feature, _now().isoformat(timespec="seconds")))
            conn.execute("DELETE FROM answers WHERE key NOT IN "
                         "(SELECT key FROM answers ORDER BY saved_at DESC, rowid DESC LIMIT ?)", (MAX_ENTRIES,))
    except Exception as e:
        _warn(e)


def forget(model, options, prompt):
    """Remove one saved answer, e.g. SQL that failed when it ran."""
    if not ENABLED:
        return
    try:
        key = _key(model, options, prompt)
        with closing(_connect()) as conn, conn:
            conn.execute("DELETE FROM answers WHERE key = ?", (key,))
    except Exception as e:
        _warn(e)


def clear():
    """Delete every saved answer. Returns how many were removed. Works even when disabled."""
    with closing(_connect()) as conn, conn:
        return conn.execute("DELETE FROM answers").rowcount


def saved_label(saved_at, tz=None):
    """'2026-12-23 09:41' in tz, for "Saved answer from ...". None = this machine's time zone."""
    return datetime.fromisoformat(saved_at).astimezone(tz).strftime("%Y-%m-%d %H:%M")
