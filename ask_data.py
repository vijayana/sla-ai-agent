# ask_data.py - Safe Text-to-SQL logic
import sqlite3
import numbers
import re
from pathlib import Path
import numpy as np
import pandas as pd
import ollama
from prompts import TEXT_TO_SQL_SYSTEM
from config import OLLAMA_MODEL

DB = "itsm.db"

# Columns whose exact stored values the LLM must see, so 'P1' becomes 'P1 - Critical'
VALUE_COLUMNS = ["priority", "status", "resolution_sla_status", "assigned_team"]
MAX_VALUES = 30  # skip a column with more distinct values than this; keeps the prompt small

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
        values = get_column_values()
        if values:
            schema += "\nExact stored values (use these verbatim in WHERE filters):\n"
            for col, vals in values.items():
                schema += f"- {col}: {', '.join(_sql_literal(v) for v in vals)}\n"
    return schema

def single_value(df):
    """(label, display text) if the result is one cell, else None - for a big-number display."""
    if df.shape != (1, 1):
        return None
    label = str(df.columns[0])
    value = df.iat[0, 0]
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return label, "No value"
    # numbers.Real also covers numpy ints/floats, which is what pandas returns
    if isinstance(value, numbers.Real) and not isinstance(value, (bool, np.bool_)):
        if float(value).is_integer():
            return label, f"{int(value):,}"
        return label, f"{value:,.2f}"
    return label, str(value)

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

def ask_llm_for_sql(question, schema):
    prompt = TEXT_TO_SQL_SYSTEM.format(schema=schema) + f"\nQuestion: {question}\nSQL:"
    res = ollama.chat(model=OLLAMA_MODEL, messages=[{"role": "user", "content": prompt}])
    sql = res["message"]["content"].strip()
    # Clean markdown if LLM adds it
    sql = sql.replace("```sql", "").replace("```", "").strip()
    return sql

_ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, getattr(sqlite3, "SQLITE_RECURSIVE", 33)}

def _read_only_authorizer(action, arg1, arg2, db_name, trigger):
    if action in _ALLOWED_ACTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() != "load_extension":
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY

def run_query(sql):
    """Second layer: read-only connection + authorizer, so nothing that slips past
    is_safe_sql can write, ATTACH files or load extensions."""
    uri = Path(DB).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        conn.set_authorizer(_read_only_authorizer)
        return pd.read_sql_query(sql, conn)
    finally:
        conn.close()