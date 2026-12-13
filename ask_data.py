# ask_data.py - Safe Text-to-SQL logic
import sqlite3
import re
import pandas as pd
import ollama
from prompts import TEXT_TO_SQL_SYSTEM
from config import OLLAMA_MODEL

DB = "itsm.db"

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
    return schema

def is_safe_sql(sql: str) -> bool:
    sql_clean = sql.strip().lower()
    if not sql_clean.startswith("select"):
        return False
    # No second statement
    if ";" in sql_clean.rstrip(";"):
        return False
    banned = ["insert", "update", "delete", "drop", "alter", "create", "truncate", "replace"]
    for word in banned:
        if re.search(rf"\b{word}\b", sql_clean):
            return False
    return True

def ask_llm_for_sql(question, schema):
    prompt = TEXT_TO_SQL_SYSTEM.format(schema=schema) + f"\nQuestion: {question}\nSQL:"
    res = ollama.chat(model=OLLAMA_MODEL, messages=[{"role": "user", "content": prompt}])
    sql = res["message"]["content"].strip()
    # Clean markdown if LLM adds it
    sql = sql.replace("```sql", "").replace("```", "").strip()
    return sql

def run_query(sql):
    conn = sqlite3.connect(DB)
    df = pd.read_sql_query(sql, conn)
    conn.close()
    return df