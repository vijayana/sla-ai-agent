# ask_data.py - Safe Text-to-SQL logic
import sqlite3
import numbers
import re
import time
from pathlib import Path
import numpy as np
import pandas as pd
import ollama
import llm_cache
from prompts import DATA_RULE, TEXT_TO_SQL_SYSTEM, clean_for_prompt
from config import OLLAMA_MODEL
from llm_log import LLMCall

DB = "itsm.db"

# Columns whose exact stored values the LLM must see, so 'P1' becomes 'P1 - Critical'
VALUE_COLUMNS = ["priority", "status", "resolution_sla_status", "assigned_team", "channel"]
MAX_VALUES = 30  # skip a column with more distinct values than this; keeps the prompt small
QUERY_TIMEOUT_S = 5  # run_query stops any query after this many seconds
MAX_ROWS = 100       # run_query returns at most this many rows


class QueryTimeout(Exception):
    """run_query stopped a query that ran longer than its time limit."""

def get_column_values(table="tickets", columns=VALUE_COLUMNS):
    """Distinct stored values per column, read from the DB. Missing columns are skipped."""
    conn = sqlite3.connect(DB)
    try:
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        values = {}
        for col in columns:
            if col not in existing:
                continue
            rows = conn.execute(
                f'SELECT DISTINCT "{col}" FROM "{table}" WHERE "{col}" IS NOT NULL ORDER BY 1 LIMIT ?',
                (MAX_VALUES + 1,),
            ).fetchall()
            if 0 < len(rows) <= MAX_VALUES:
                values[col] = [str(r[0]) for r in rows]
        return values
    finally:
        conn.close()

def _sql_literal(value):
    return "'" + value.replace("'", "''") + "'"

def get_schema():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [r[0] for r in cur.fetchall()]
    schema = ""
    for t in tables:
        cur.execute(f"PRAGMA table_info({t})")
        cols = [r[1] for r in cur.fetchall()]
        schema += f"Table {t}: {', '.join(cols)}\n"
    conn.close()
    if "tickets" in tables:
        # A value that cleaning would change (or that is not a known value) is left out, not
        # altered: the LLM copies these verbatim into WHERE filters, so an altered value matches nothing
        values = {col: kept for col, vals in get_column_values().items()
                  if (kept := [v for v in vals if clean_for_prompt(v, col) == v])}
        if values:
            schema += "\nExact stored values (use these verbatim in WHERE filters):\n"
            for col, vals in values.items():
                schema += f"- {col}: {', '.join(_sql_literal(v) for v in vals)}\n"
    return schema

def _is_number(value):
    # numbers.Real also covers numpy ints/floats, which is what pandas returns
    return isinstance(value, numbers.Real) and not isinstance(value, (bool, np.bool_)) and not pd.isna(value)

def _format_value(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "No value"
    if _is_number(value):
        if float(value).is_integer():
            return f"{int(value):,}"
        return f"{value:,.2f}"
    return str(value)

def single_value(df):
    """(label, display text) for a big-number display, else None.

    - one cell: label is the column name, e.g. ("count", "3")
    - one row of one text + one number: label is the text, e.g. ("Cloud Ops", "8")
    """
    if df.shape == (1, 1):
        return str(df.columns[0]), _format_value(df.iat[0, 0])
    if df.shape == (1, 2):
        a, b = df.iat[0, 0], df.iat[0, 1]
        if isinstance(a, str) and (_is_number(b) or pd.isna(b)):
            return a, _format_value(b)
        if isinstance(b, str) and (_is_number(a) or pd.isna(a)):
            return b, _format_value(a)
    return None

def should_chart(df):
    """Bar chart only for 2+ rows of (label, number) - one bar tells you nothing."""
    return len(df.columns) == 2 and len(df) >= 2 and pd.api.types.is_numeric_dtype(df.iloc[:, 1])

# 'text' with '' as an escaped quote
_STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")
_BANNED = [
    "insert", "update", "delete", "drop", "alter", "create", "truncate", "replace",
    "attach", "detach", "pragma", "vacuum", "reindex", "load_extension",
]

def is_safe_sql(sql: str) -> bool:
    """First layer: one read-only SELECT (or WITH ... SELECT). run_query is the second layer."""
    sql_clean = sql.strip().lower()
    if not (sql_clean.startswith("select") or sql_clean.startswith("with")):
        return False
    # Check the SQL with string values blanked out, so 'Pending Update' or 'a;b' don't count
    code = _STRING_LITERAL.sub("''", sql_clean)
    # Comments can hide intent; the LLM is told to return bare SQL
    if "--" in code or "/*" in code:
        return False
    # No second statement
    if ";" in code.rstrip().rstrip(";"):
        return False
    for word in _BANNED:
        if re.search(rf"\b{word}\b", code):
            return False
    return True

# Temperature 0: the same question should give the same SQL every time
SQL_OPTIONS = {"temperature": 0}


def _sql_prompt(question, schema):
    return TEXT_TO_SQL_SYSTEM.format(schema=schema, data_rule=DATA_RULE) + f"\nQuestion: {question}\nSQL:"


def ask_llm_for_sql(question, schema, feature="text_to_sql", refresh=False, cache_info=None):
    """SQL for the question: a saved one if the cache is on, else from the LLM.
    Never saves: SQL is only worth saving once it has run (see answer_question)."""
    prompt, options = _sql_prompt(question, schema), SQL_OPTIONS
    saved = llm_cache.lookup(feature, OLLAMA_MODEL, options, prompt, refresh, cache_info)
    if saved is not None:
        return saved
    with LLMCall(feature, OLLAMA_MODEL, prompt) as call:
        res = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[{"role": "user", "content": prompt}],
            options=options,
        )
        call.done(res)
    sql = res["message"]["content"].strip()
    # Clean markdown if LLM adds it
    sql = sql.replace("```sql", "").replace("```", "").strip()
    # Sometimes it repeats the prompt's "SQL:" label; is_safe_sql would refuse the good query behind it
    return re.sub(r"^SQL:\s*", "", sql, flags=re.I)


def forget_answer(question, feature="text_to_sql"):
    """Remove the saved SQL for this question, e.g. after a user reports it as wrong."""
    llm_cache.forget(OLLAMA_MODEL, SQL_OPTIONS, _sql_prompt(question, get_schema()))


def answer_question(question, refresh=False, cache_info=None, feature="text_to_sql"):
    """Ask Your Data, start to end: SQL (saved or from the LLM), is_safe_sql, then a live run_query.

    Returns (sql, df, error). error is None, "unsafe" or the exception run_query raised.
    The SQL is saved only after it ran without error, so SQL that fails or times out is asked
    for again next time. Any failure also removes a saved entry (a stale one, or the one
    "Generate again" replaced). Results are never saved: the numbers are always live.
    """
    schema = get_schema()
    info = {} if cache_info is None else cache_info
    sql = ask_llm_for_sql(question, schema, feature, refresh, info)
    prompt = _sql_prompt(question, schema)
    try:
        if sql == "CANNOT_ANSWER" or not is_safe_sql(sql):
            error, df = "unsafe", None
        else:
            # Module value read at call time, so tests can use a short limit
            df, error = run_query(sql, timeout=QUERY_TIMEOUT_S), None
    except Exception as e:  # shown to the user by the caller, as before
        error, df = e, None
    if error is not None:
        llm_cache.forget(OLLAMA_MODEL, SQL_OPTIONS, prompt)
        info.pop("saved_at", None)  # it is no longer a saved answer
    elif not info.get("saved_at"):  # fresh SQL that worked; a hit keeps its original date
        llm_cache.save(feature, OLLAMA_MODEL, SQL_OPTIONS, prompt, sql)
    return sql, df, error

_ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, getattr(sqlite3, "SQLITE_RECURSIVE", 33)}
_SCHEMA_TABLES = {"sqlite_master", "sqlite_schema", "sqlite_temp_master", "sqlite_temp_schema"}

def _read_only_authorizer(action, arg1, arg2, db_name, trigger):
    # arg1 is the table for a READ; get_schema reads the schema on its own connection
    if action == sqlite3.SQLITE_READ and (arg1 or "").lower() in _SCHEMA_TABLES:
        return sqlite3.SQLITE_DENY
    if action in _ALLOWED_ACTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() != "load_extension":
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY

def run_query(sql, timeout=QUERY_TIMEOUT_S, max_rows=MAX_ROWS):
    """Second layer: read-only connection + authorizer, so nothing that slips past
    is_safe_sql can write, ATTACH files, load extensions or read the schema.

    Stops after `timeout` seconds (raises QueryTimeout) - is_safe_sql lets an endless
    WITH RECURSIVE through. Returns at most `max_rows` rows; df.attrs["truncated"] says
    whether more existed.
    """
    uri = Path(DB).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    deadline = time.monotonic() + timeout
    try:
        conn.set_authorizer(_read_only_authorizer)
        # Called every 1000 SQLite steps; a true result interrupts the query
        conn.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        try:
            cur = conn.execute(sql)
            rows = cur.fetchmany(max_rows + 1)  # one extra row tells us the result was cut
        except sqlite3.OperationalError as e:
            if time.monotonic() > deadline:
                raise QueryTimeout(f"Query stopped after {timeout} seconds: it was taking too long.") from e
            raise
        df = pd.DataFrame.from_records(rows[:max_rows], columns=[d[0] for d in cur.description],
                                       coerce_float=True)
        df.attrs["truncated"] = len(rows) > max_rows
        return df
    finally:
        conn.close()