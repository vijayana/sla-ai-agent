# ask_data.py - Safe Text-to-SQL logic
import difflib
import sqlite3
import numbers
import re
import time
from pathlib import Path
import numpy as np
import pandas as pd
import ollama
import llm_cache
from ask_checks import (CHECKED_COLUMNS, NO_CSAT_AVERAGE, NotAnswered, compared_values, has_plain_csat, name_words,
                        needs_plain_csat, question_problem)
from prompts import DATA_RULE, TEXT_TO_SQL_SYSTEM, clean_for_prompt
from config import KNOWN_VALUES, OLLAMA_MODEL
from llm_log import LLMCall

DB = "itsm.db"

# Columns whose exact stored values the LLM must see, so 'P1' becomes 'P1 - Critical'
VALUE_COLUMNS = ["priority", "status", "category", "resolution_sla_status", "assigned_team", "channel"]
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


def _sql_prompt(question, schema, note=""):
    return TEXT_TO_SQL_SYSTEM.format(schema=schema, data_rule=DATA_RULE) + f"\nQuestion: {question}\n{note}SQL:"


def ask_llm_for_sql(question, schema, feature="text_to_sql", refresh=False, cache_info=None, note=""):
    """SQL for the question: a saved one if the cache is on, else from the LLM.
    Never saves: SQL is only worth saving once it has run (see answer_question)."""
    prompt, options = _sql_prompt(question, schema, note), SQL_OPTIONS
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


# --- LL-36: the values in the SQL must exist, or the answer is a false 0 ---

MAX_CLOSE_NAMES = 3
MAX_NAMES = 10_000  # read all names: "fits exactly one agent" is only true if every agent was looked at


def _stored(column):
    """Every value in the column now, plus the hand-written known ones. Never put these in a prompt:
    only what the user typed and config.KNOWN_VALUES may go there."""
    try:
        rows = run_query(f"SELECT DISTINCT {column} FROM tickets WHERE {column} IS NOT NULL", max_rows=MAX_NAMES)
    except sqlite3.OperationalError:  # no such column: the SQL that uses it fails by itself
        return []
    return list(dict.fromkeys([str(v) for v in rows.iloc[:, 0]] + KNOWN_VALUES.get(column, [])))


def _showable(column):
    """Stored values that may be shown as a name: the same rule as get_schema."""
    return [v for v in _stored(column) if clean_for_prompt(v, column) == v]


def _agents_called(text):
    """Agents whose name holds every word of text ('Kenji', 'Sato')."""
    words = name_words(text)
    return [a for a in _showable("assigned_agent") if words and words <= name_words(a)]


def _which_agent(agents):
    return f"Which agent do you mean: {' or '.join(agents[:MAX_CLOSE_NAMES + 2])}? Please ask again with the full name."


# Names that are also ordinary words count as a name only with a capital, and not as the first word
_ORDINARY_WORDS = {"will", "may", "mark", "bill", "grant", "long", "day", "young", "high", "low", "an", "so", "do", "in", "no"}


def _names_in(question):
    """(note for the LLM, problem). The note says which column holds an agent or client named in the question.
    It repeats only words the user typed, so a value planted in the data can't get into the prompt."""
    lines, rest = [], question
    for column in ("assigned_agent", "client_account"):
        for name in sorted(_showable(column), key=len, reverse=True):
            if m := re.search(rf"(?<!\w){re.escape(name)}(?!\w)", rest, re.I):
                lines.append(f"- {_sql_literal(m[0])} is a value of {column}")
                rest = rest[:m.start()] + " , " + rest[m.end():]
    words = [w for i, w in enumerate(re.findall(r"[^\W\d_]+", rest))
             if len(w) > 1 and (w.lower() not in _ORDINARY_WORDS or (i > 0 and w[0].isupper()))]
    fits = {w: found for w in dict.fromkeys(words) if (found := _agents_called(w))}
    sure = {found[0] for found in fits.values() if len(found) == 1}
    for word, found in fits.items():
        if len(found) == 1:
            lines.append(f"- {_sql_literal(word)} is an agent: use assigned_agent = {_sql_literal(word)}")
        elif not sure & set(found):  # "Chen" alone; in "Chen, David" the other word settles it
            return "", NotAnswered(_which_agent(found))
    return "".join(f"{line}\n" for line in lines), None


def _call(functions, inside):
    for f in reversed(functions):
        inside = f"{f}({inside})"
    return inside


def _apply(functions, text):
    for f in reversed(functions):
        text = {"lower": str.lower, "upper": str.upper, "trim": str.strip}[f](text)
    return text


def _exists(c, value):
    """Does the comparison match at least one stored or known value? SQLite decides, so LIKE and LOWER work as
    they will in the query itself. A known value with no tickets exists: its 0 is true."""
    known = KNOWN_VALUES.get(c.column, [])
    values = f"SELECT {c.column} AS v FROM tickets" + " UNION SELECT ?" * len(known)
    try:
        return len(run_query(f"SELECT 1 FROM ({values}) WHERE {_call(c.column_functions, 'v')} {c.like or '='} "
                             f"{_call(c.value_functions, '?')} LIMIT 1", timeout=QUERY_TIMEOUT_S, params=(*known, value))) > 0
    except sqlite3.OperationalError:  # no such column: the SQL that uses it fails by itself
        return True


def _corrected(c):
    """The stored spelling of a value that differs only in capitals, or of an agent's first or last name.
    None if there is no single match."""
    if c.like and re.search(r"[%_*?]", c.value):
        return None
    found = [v for v in _stored(c.column) if v.casefold() == c.value.strip().casefold()]
    if not found and c.column == "assigned_agent":
        found = _agents_called(c.value)
        if len(found) > 1:
            raise NotAnswered(_which_agent(found))
    if len(found) != 1:
        return None
    value = _apply(c.column_functions, found[0])
    return value if _exists(c, value) else None


def _plain(value):
    """A value as a person would write it: cleaned, without LIKE wildcards."""
    return clean_for_prompt(value.strip("%*"))


def close_names(value, column):
    """Up to 3 stored names like this one, from its own column first."""
    text, words, out = value.casefold(), name_words(value), []
    for col in [column] + [c for c in CHECKED_COLUMNS if c != column]:
        for name in _showable(col):
            parts = name_words(name)
            if (words and words <= parts or difflib.get_close_matches(text, [name.casefold()], cutoff=0.7)
                    or difflib.get_close_matches(text, parts, cutoff=0.8)):
                out.append(name if col == column else f"{name} ({CHECKED_COLUMNS[col]})")
    return out[:MAX_CLOSE_NAMES]


def _not_found(missing):
    parts = []
    for column, value in missing:
        close = close_names(value, column)
        parts.append(f"no {CHECKED_COLUMNS[column]} is called '{value}'. "
                     + (f"Close names: {', '.join(close)}." if close else "Check the spelling."))
    return "Not found: " + " Also, ".join(parts)


def _why_wrong(column, value):
    """One line for the second try: the value the LLM wrote, and where it belongs. No stored agent or client name."""
    line = f"- {column} has no value {_sql_literal(value)}."
    for other in CHECKED_COLUMNS:
        if other != column and value.casefold() in [v.casefold() for v in _stored(other)]:
            return f"{line} It is a value of {other}\n"
    if column != "assigned_agent" and len(_agents_called(value)) == 1:
        return f"{line} It is an agent: use assigned_agent\n"
    if column in KNOWN_VALUES:
        return f"{line} Use one of: {', '.join(_sql_literal(v) for v in KNOWN_VALUES[column])}\n"
    return f"{line}\n"


def _check_sql(question, sql):
    """(sql, what is wrong, problem). sql: with stored spellings filled in. What is wrong: lines for a second try,
    or "" if it is not worth one. problem: None, "unsafe" or a NotAnswered."""
    csat = needs_plain_csat(question)
    csat_line = "- Average CSAT is AVG(csat_score_1_5), one plain average for each client or team. Never percentages\n"
    if sql == "CANNOT_ANSWER":
        return sql, csat_line if csat else "", "unsafe"
    if not is_safe_sql(sql):
        return sql, "", "unsafe"
    missing, changes = [], {}
    for c in compared_values(sql):
        if not c.value.strip() or _exists(c, c.value):  # status != '' asks for no name
            continue
        try:
            value = _corrected(c)
        except NotAnswered as e:
            return sql, "", e
        if value is None:
            missing.append((c.column, _plain(c.value)))
        else:
            changes[c.span] = value
    for (start, end), value in sorted(changes.items(), reverse=True):
        sql = sql[:start] + _sql_literal(value) + sql[end:]
    if not is_safe_sql(sql):  # it was changed, so it is checked again
        return sql, "", "unsafe"
    missing = list(dict.fromkeys(missing))
    wrong = "".join(_why_wrong(column, value) for column, value in missing)
    problem = NotAnswered(_not_found(missing)) if missing else None
    if csat and not has_plain_csat(sql):
        wrong, problem = wrong + csat_line, problem or NotAnswered(NO_CSAT_AVERAGE)
    return sql, wrong, problem


def checked_sql(question, schema, feature="text_to_sql", refresh=False, cache_info=None):
    """SQL that may run, or the reason there is none: (sql, problem). The dashboard and both evals use this.

    The LLM is asked at most twice: the second time it is told what was wrong. A saved SQL is checked like a new one.
    problem: None, "unsafe", or an exception to show (NotAnswered: no number; QueryTimeout: a check took too long).
    """
    info = {} if cache_info is None else cache_info
    if reason := question_problem(question):
        return "", NotAnswered(reason)
    try:
        note, problem = _names_in(question)
        if problem:
            return "", problem
        sql = ask_llm_for_sql(question, schema, feature, refresh, info, note)
        sql, wrong, problem = _check_sql(question, sql)
        if not wrong:
            return sql, problem
        info.pop("saved_at", None)  # what comes now is not the saved answer
        filtered = {c.column for c in compared_values(sql)}
        note += f"Your last SQL was wrong:\n{wrong}If no stored value fits, return CANNOT_ANSWER\n"
        again = ask_llm_for_sql(question, schema, feature, refresh=True, note=note)
        again, wrong, second = _check_sql(question, again)
        # Giving up, or dropping the filter that failed (which would count every ticket), answers nothing
        if again == "CANNOT_ANSWER" or (second is None and len({c.column for c in compared_values(again)}) < len(filtered)):
            return again, problem
        return again, second
    except QueryTimeout as e:
        return "", e


def forget_answer(question):
    """Remove the saved SQL for this question, e.g. after a user reports it as wrong."""
    llm_cache.forget(OLLAMA_MODEL, SQL_OPTIONS, _sql_prompt(question, get_schema(), _names_in(question)[0]))


def answer_question(question, refresh=False, cache_info=None, feature="text_to_sql"):
    """Ask Your Data, start to end: checked_sql (saved or from the LLM), then a live run_query.

    Returns (sql, df, error). error is None, "unsafe", or an exception: NotAnswered (its text is for the
    user) or what run_query raised.
    The SQL is saved only after it ran without error, so SQL that fails or times out is asked
    for again next time. Any failure also removes a saved entry (a stale one, or the one
    "Generate again" replaced). Results are never saved: the numbers are always live.
    """
    schema = get_schema()
    info = {} if cache_info is None else cache_info
    sql, error = checked_sql(question, schema, feature, refresh, info)
    df = None
    if error is None:
        try:
            # Module value read at call time, so tests can use a short limit
            df = run_query(sql, timeout=QUERY_TIMEOUT_S)
        except Exception as e:  # shown to the user by the caller, as before
            error = e
    if error is not None:
        forget_answer(question)
        info.pop("saved_at", None)  # it is no longer a saved answer
    elif not info.get("saved_at"):  # fresh SQL that worked; a hit keeps its original date
        # Under the first prompt, also after a second try: the next ask finds it at once
        llm_cache.save(feature, OLLAMA_MODEL, SQL_OPTIONS, _sql_prompt(question, schema, _names_in(question)[0]), sql)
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

def run_query(sql, timeout=QUERY_TIMEOUT_S, max_rows=MAX_ROWS, *, params=()):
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
            cur = conn.execute(sql, params)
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