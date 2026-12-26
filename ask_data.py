# ask_data.py - Safe Text-to-SQL logic
import calendar
import difflib
import itertools
import sqlite3
import numbers
import re
import time
from datetime import date
from pathlib import Path
import numpy as np
import pandas as pd
import ollama
import llm_cache
from ask_checks import (BAD_DAYS, CHECKED_COLUMNS, CLOCK, DATE_COLUMNS, DAYS_NOT_SET, DROPPED, NO_YEAR, FILTER_COLUMNS, NO_CSAT_AVERAGE, UNASKED_FILTER, UNCLEAR_LENGTH, UNCLEAR_STATUS,
                        UNCLEAR_TIME, WHICH_YEAR, WRONG_HAPPIEST, WRONG_STATUS, WRONG_TIME, NotAnswered, all_conditions, asked_days, calculation, columns_in, compared_values, fix_dates, happiest_order,
                        has_plain_csat, is_date_filter, limit_to_days, may_mean_a_count, months_without_year, name_words, names_day_range, named_filters, named_values, needs_plain_csat, no_date_asked, only_plain_words,
                        question_problem, ranks_by_csat, ranks_by_made_up_score, sql_times, status_filters,
                        status_meaning, take_apart, time_column, understood, uses_clock, uses_time, wanted_times)
from prompts import DATA_RULE, TEXT_TO_SQL_SYSTEM, clean_for_prompt
from config import KNOWN_VALUES, OLLAMA_MODEL, TICKETS_DB
from llm_log import LLMCall

DB = TICKETS_DB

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


def data_period():
    """First and last month of the tickets, "2026-09 to 2026-11". Worked out by SQLite, so it holds only digits."""
    first, last = run_query("SELECT MIN(strftime('%Y-%m', created_at)), MAX(strftime('%Y-%m', created_at)) FROM tickets").iloc[0]
    return f"{first} to {last}"


def _month_without_year(question):
    """A month that the tickets hold in more than one year: the SQL would add them up (LL-39)."""
    for name, number in months_without_year(question):
        if run_query("SELECT COUNT(DISTINCT strftime('%Y', created_at)) FROM tickets WHERE strftime('%m', created_at) = ?",
                     params=(number,)).iat[0, 0] > 1:
            return NotAnswered(NO_YEAR.format(name))
    return None


def _asked_days(question):
    """(column, first, last) if the question names a range of days, else None (LL-41). Raises NotAnswered in any doubt.
    Without a year: the only year in which the tickets hold that month."""
    if not names_day_range(question):
        return None
    for column in ("assigned_agent", "client_account"):  # a client called "Closed Monday Ltd" says nothing about dates
        for name in sorted(_showable(column), key=len, reverse=True):
            if len(name.split()) > 1:
                question = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "it", question, flags=re.I)
    column, *days = asked_days(question)
    found = []
    for year, month, day in days:
        if year is None:
            years = run_query(f"SELECT DISTINCT strftime('%Y', {column}) FROM tickets WHERE strftime('%m', {column}) = ?", params=(f"{month:02d}",))
            if len(years) != 1:
                raise NotAnswered(NO_YEAR.format(calendar.month_name[month]) if len(years) else WHICH_YEAR)
            year = int(years.iat[0, 0])
        try:
            found.append(date(year, month, day))
        except ValueError:  # 31 November, or month 13
            raise NotAnswered(BAD_DAYS) from None
    if found[0] > found[1]:
        raise NotAnswered(BAD_DAYS)
    return column, *map(str, found)


def _sql_prompt(question, schema, note=""):
    return TEXT_TO_SQL_SYSTEM.format(schema=schema, data_rule=DATA_RULE, period=data_period()) + f"\nQuestion: {question}\n{note}SQL:"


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


def _question_note(question):
    """(note for the LLM, problem): the names in the question, a range of days, and what a status word in it means."""
    note, problem = _names_in(question)
    if not problem and names_day_range(question):  # without it Qwen refused "from 1 to 15 October 2026" (LL-40)
        note += "- A range of days: created_at >= the first day AND created_at < the day after the last day, each written as 'YYYY-MM-DD'\n"
    meaning = status_meaning(question)
    if problem or not meaning:
        return note, problem
    word, condition = meaning
    if not condition:
        return "", NotAnswered(UNCLEAR_STATUS)
    # Without the last sentence the LLM dropped the category from "open network tickets"
    return f"{note}- {_sql_literal(word)} here means: {condition}. Keep every other condition in the question\n", None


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


# --- LL-37, LL-39: times, filters nobody asked for, and happiest or unhappiest ---

def _number(amount):
    """A sum such as "3 * 60 * 24" worked out by SQLite, as in the query itself. None if it is not a sum."""
    try:
        return float(run_query(f"SELECT {amount}").iat[0, 0])
    except (sqlite3.Error, TypeError, ValueError):
        return None


def _wrong_time(question, sql):
    """(line for a second try, problem) if the SQL does not hold exactly the times in the question, else None."""
    wanted, found = wanted_times(question), sql_times(sql, _number)
    if not wanted:  # a time in the SQL that is not in the question was made up or misread
        return ("", NotAnswered(UNCLEAR_LENGTH)) if found else None
    column = time_column(question)
    if any(sign is None for sign, _ in wanted):
        if found and all(sign == "=" and minutes in {m for _, m in wanted} for _, sign, minutes in found):
            return None  # "a 4 hour target"
        return ("", NotAnswered(UNCLEAR_LENGTH)) if found or column or uses_time(sql) or columns_in(sql) & {"resolved_at", "first_response_at"} else None
    if column is None:
        return ("", NotAnswered(UNCLEAR_TIME)) if uses_time(sql) else None
    if found == {(column, sign, minutes) for sign, minutes in wanted}:
        return None
    times = " and ".join(f"{column} {sign} {minutes:g}" for sign, minutes in sorted(wanted, reverse=True))
    return f"- {column} is in minutes. The time in the question means: {times}\n", NotAnswered(WRONG_TIME)


def _wrong_status(question, sql):
    """(line for a second try, problem) if the SQL does not pick exactly the statuses the question means, else None."""
    meaning = status_meaning(question)
    if not meaning:
        return None
    word, condition = meaning
    filters = status_filters(sql) if condition else None
    if filters is None:
        return "", NotAnswered(WRONG_STATUS if condition else UNCLEAR_STATUS)
    # Compared over every status there is, not over the tickets: today's tickets may match by luck
    statuses = _stored("status")
    values = "SELECT ? AS status" + " UNION SELECT ?" * (len(statuses) - 1)
    try:
        right = filters and run_query(f"SELECT COUNT(*) FROM ({values}) WHERE COALESCE(({' AND '.join(f'({f})' for f in filters)}), 0) "
                                      f"<> COALESCE(({condition}), 0)", params=statuses).iat[0, 0] == 0
    except sqlite3.Error:  # another column in the same condition
        right = False
    if right:
        return None
    return f"- {_sql_literal(word)} means exactly: {condition}. Change only the status filter\n", NotAnswered(WRONG_STATUS)


def _picked(column, conditions):
    """The values of a column that the conditions let through, of all stored and known ones. None without a condition."""
    parts, known = [p for p in conditions if column in columns_in(p)], KNOWN_VALUES.get(column, [])
    if not parts:
        return None
    values = f"SELECT {column} FROM tickets" + " UNION SELECT ?" * len(known)
    try:
        return set(run_query(f"SELECT {column} FROM ({values}) WHERE {' AND '.join(f'({p})' for p in parts)}",
                             max_rows=MAX_NAMES, params=known).iloc[:, 0])
    except sqlite3.Error:  # another column in the same condition
        return set()


def _dropped(question, sql):
    """(line for a second try, problem, columns) if the question holds a status word and also names a category, priority,
    team, channel, client or agent that the SQL does not use, else None. The hint about the status word can cause this."""
    if not status_meaning(question):
        return None
    named = _named(question)
    query = take_apart(sql)
    if not named or query is None:  # None: _wrong_status has refused it
        return None
    columns = {column for _, ways in named for column, _, _ in ways}
    conditions = all_conditions(query)
    picked = {c: _picked(c, conditions) for c in columns}
    every = {c: set(_stored(c)) for c in columns}
    _, group, _, limit = calculation(sql)
    grouped = columns_in((group or "") + (query.before if re.search(r"\b\d+\b", group or "") else "")) if not limit else set()

    def used(choice):
        """Does the SQL pick exactly these values?"""
        for column in columns:
            mine = [(values, out) for c, values, out in choice if c == column]
            wanted = set().union(*(v for v, out in mine if not out)) or every[column]
            wanted = wanted - set().union(*(v for v, out in mine if out))
            if not mine and picked[column] is None or mine and picked[column] == wanted:
                continue
            # Every group is shown, so also the one that was asked for. Not if the word may mean another column
            if not (mine and picked[column] is None and column in grouped
                    and all(len({c for c, _, _ in ways}) == 1 for _, ways in named if column in {c for c, _, _ in ways})):
                return False
        return True

    if any(used(choice) for choice in itertools.product(*(ways for _, ways in named))):
        return None
    missing = [n for n in named if not any(picked[c] is not None and (picked[c].isdisjoint(v) if out else v <= picked[c]) for c, v, out in n[1])] or named
    lines = ""
    for word, ways in missing:
        filters = []
        for column, values, out in ways:  # a stored agent or client name stays out: only the user's own word goes in
            if column == "client_account":
                filters.append(f"{column} {'NOT ' * out}LIKE {_sql_literal('%' + '%'.join(re.findall(r'[^\W_]+', word)) + '%')}")
            else:
                filters += [f"{column} {'!=' if out else '='} {_sql_literal(v)}" for v in ([word] if column == "assigned_agent" else sorted(values))]
        lines += f"- The question also says {_sql_literal(word)}: add the filter {' or the filter '.join(filters)}. Keep everything else the same\n"
    return lines, NotAnswered(DROPPED.format(", ".join(f"'{word}'" for word, _ in missing))), {c for _, ways in missing for c, _, _ in ways}


def _named(question):
    """What the question names, besides a status (see named_values)."""
    return named_values(question, {c: _showable(c) for c in CHECKED_COLUMNS if c != "status"}, _ORDINARY_WORDS)


def _all_name_words():
    return {w for column in CHECKED_COLUMNS if column != "status" for v in _showable(column) for w in name_words(v)}


def _rows(sql):
    return run_query(sql).astype(object).where(lambda d: d.notna(), None).values.tolist()


def _unasked_filters(question, sql):
    """(columns, the SQL without them): what this query filters on although the question does not ask for it.
    In a time query status and SLA always count; any other filter only if code understands every word of the question (LL-39, number 18).
    A date filter counts if the question surely asks for no date (LL-40, number 19).
    Columns None: the SQL can't be taken apart. A filter that does not change the answer is no problem.
    shortcut: a filter inside CASE WHEN (a percentage) is not seen; look there too when users report it."""
    unasked = FILTER_COLUMNS - named_filters(question) if uses_time(sql) else set()
    query = take_apart(sql)
    if query is None:
        return (None if unasked & columns_in(sql) else set()), sql
    others = set()
    if query.parts and understood(question, _all_name_words()):
        named = {column for _, ways in _named(question) for column, _, _ in ways}
        others = (set(CHECKED_COLUMNS) | FILTER_COLUMNS) - named_filters(question) - named - unasked
    time_only, unasked = unasked, unasked | others
    dates = DATE_COLUMNS if query.parts and no_date_asked(question, _all_name_words()) else set()
    stored = {c.lower() for c in run_query("SELECT * FROM tickets LIMIT 1").columns} if dates else set()
    found, keep = set(), []
    for part in query.parts:
        columns = columns_in(part)
        sides = re.split(r"\bor\b", part, flags=re.I)
        if columns & dates and any(map(is_date_filter, sides)):
            if not all(map(is_date_filter, sides)) or columns & stored - DATE_COLUMNS:
                return None, sql  # removing the date would also remove another condition
            found |= columns & dates
            continue
        # "Compliance tickets": too general for named_values, but it is a word of the value
        if not columns & unasked or not columns & time_only and _replaces(question, set(), part):
            keep.append(part)
        elif re.search(r"\bor\b", part, re.I) and any(not columns_in(p) & unasked for p in sides):
            return None, sql  # one side is a filter that was asked for
        else:
            found |= columns & unasked
    if not found:
        return set(), sql
    without = f"{query.before}{' WHERE ' + ' AND '.join(keep) if keep else ''} {query.after}".strip()
    try:
        return (set() if _rows(sql) == _rows(without) else found), without
    except sqlite3.Error:  # the SQL that uses a wrong column fails by itself
        return set(), sql


def _remove_line(columns):
    """One line for a second try. Columns only: a value may be a stored name, which must not get into the prompt."""
    return (f"- Also remove every filter on {' and every filter on '.join(sorted(columns))}: the question does not ask for that. "
            "Keep every other filter\n")


def _ranks_happiest(question, sql):
    """Does the SQL rank by average CSAT? "The most satisfied customers" may also be a count, if that has the same winner."""
    if ranks_by_csat(question, sql):
        return True
    query, order = take_apart(sql), happiest_order(question)
    if query is None or not order or not may_mean_a_count(question):
        return False
    group = re.match(r"select (\w+)", query.before)
    if not group or group[1] not in CHECKED_COLUMNS:
        return False
    where = " AND ".join(p for p in query.parts if "csat_score_1_5" not in p) or "1"
    try:
        best = _rows(f"SELECT {group[1]} FROM tickets WHERE {where} GROUP BY 1 ORDER BY AVG(csat_score_1_5) {order} LIMIT 1")
        return [r[0] for r in _rows(sql)[:1]] == [r[0] for r in best]
    except sqlite3.Error:
        return False


def _same_tickets(a, b):
    """Do two conditions pick the same tickets? Asked in the database, so another way to write a filter is fine."""
    try:
        return run_query(f"SELECT COUNT(*) FROM tickets WHERE COALESCE(({a}), 0) <> COALESCE(({b}), 0)").iat[0, 0] == 0
    except sqlite3.Error:
        return False


def _replaces(question, columns, part):
    """Is this new filter what the user asked for: on the column that was wrong, or on a name in the question?"""
    said = name_words(question)
    return bool(compared_values(part)) and all(c.column in columns or name_words(c.value) & said for c in compared_values(part))


def _same_question(question, first, second):
    """May the second try be shown? Only if it changed nothing but what was wrong: every other filter, the calculation,
    the grouping, the order and the limit must be the same. Any doubt gives False."""
    a, b = take_apart(first), take_apart(second)
    if a is None or b is None:
        return False
    fixed = _unasked_filters(question, first)[0] or set()
    if _wrong_status(question, first):
        fixed |= {"status"}
    if dropped := _dropped(question, first):  # the new filter itself is checked by _dropped in the second SQL
        fixed |= dropped[2]
    times = _wrong_time(question, first) is not None
    score = (needs_plain_csat(question) and not has_plain_csat(first)
             or happiest_order(question) is not None and not _ranks_happiest(question, first))
    if times:
        fixed |= {"actual_response_mins", "actual_resolution_mins", "response_sla_target_mins", "resolution_sla_target_mins", "julianday"}
    if score:
        fixed |= {"csat_score_1_5"}
        if calculation(first)[1] not in (None, calculation(second)[1]):  # the sum was wrong, the group was not
            return False
    elif calculation(first, times) != calculation(second, times):
        return False
    stored = {c.lower() for c in run_query("SELECT * FROM tickets LIMIT 1").columns}
    no_date = no_date_asked(question, _all_name_words())  # then a second try may drop a range that changed nothing
    a, b = ([p for p in q.parts if not columns_in(p) & fixed and not (no_date and is_date_filter(p))] for q in (a, b))
    replaced = [p for p in a if any(not _exists(c, c.value) for c in compared_values(p))]
    if replaced:  # a value that does not exist: one filter for each may be new, and each other one must still be there
        for part in (p for p in a if p not in replaced):
            same = next((p for p in b if columns_in(p) & stored == columns_in(part) & stored and _same_tickets(p, part)), None)
            if same is None:
                return False
            b.remove(same)
        columns = {c.column for p in replaced for c in compared_values(p)}
        return len(b) == len(replaced) and all(_replaces(question, columns, p) for p in b)
    if score:  # the first SQL may also have missed a filter that the user named
        b = [p for p in b if columns_in(p) & stored <= set().union(*map(columns_in, a)) or not _replaces(question, set(), p)]
    if set().union(*map(columns_in, a)) & stored != set().union(*map(columns_in, b)) & stored:
        return False
    return _same_tickets(" AND ".join(a) or "1", " AND ".join(b) or "1")


def _check_meaning(question, sql):
    """(lines for a second try, problem): does the SQL ask what the user asked? Lines "" with a problem: refuse now."""
    lines, problem = "", None
    if wrong := _wrong_time(question, sql):
        lines, problem = wrong
        if not lines:
            return wrong
    if wrong := _wrong_status(question, sql):
        if not wrong[0]:
            return wrong
        lines, problem = lines + wrong[0], problem or wrong[1]
    if dropped := _dropped(question, sql):
        lines, problem = lines + dropped[0], problem or dropped[1]
    filters, _ = _unasked_filters(question, sql)
    if filters is None or filters:
        # In a time query an unknown word may be the reason for the filter ("tardy"): dropping it would give a wrong number
        if filters is None or uses_time(sql) and filters & FILTER_COLUMNS and not only_plain_words(question, _all_name_words()):
            return "", NotAnswered(UNASKED_FILTER)
        lines += _remove_line(filters)
        problem = problem or NotAnswered(UNASKED_FILTER)
    happiest = happiest_order(question)
    if happiest == "" or happiest is None and ranks_by_made_up_score(question, sql):
        return "", NotAnswered(WRONG_HAPPIEST)
    if happiest and not _ranks_happiest(question, sql):
        order = "ASC, lowest first" if happiest == "asc" else "DESC, highest first"
        lines += ("- Happy or unhappy is the average CSAT: SELECT the group column and AVG(csat_score_1_5) AS avg_csat, GROUP BY it, "
                  f"ORDER BY avg_csat {order}. No filter on csat_score_1_5\n")
        problem = problem or NotAnswered(WRONG_HAPPIEST)
    return lines, problem


def _check_sql(question, sql):
    """(sql, what is wrong, problem). sql: with stored spellings filled in. What is wrong: lines for a second try,
    or "" if it is not worth one. problem: None, "unsafe" or a NotAnswered."""
    csat = needs_plain_csat(question)
    csat_line = "- Average CSAT is AVG(csat_score_1_5), one plain average for each client or team. Never percentages\n"
    if sql == "CANNOT_ANSWER":
        return sql, (csat_line if csat else "") + (_check_meaning(question, sql)[0] if happiest_order(question) else ""), "unsafe"
    if not is_safe_sql(sql):
        return sql, "", "unsafe"
    try:
        if days := _asked_days(question):  # code writes this filter, whatever dates the AI wrote (LL-41)
            stored = {c.lower() for c in run_query("SELECT * FROM tickets LIMIT 1").columns}
            limited = limit_to_days(sql, *days, stored)
            if limited is None:
                return sql, "", NotAnswered(DAYS_NOT_SET)
            sql = limited
    except NotAnswered as e:
        return sql, "", e
    if uses_clock(sql):
        return sql, "", NotAnswered(CLOCK)
    sql = fix_dates(question, sql)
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
    lines, unclear = _check_meaning(question, sql)
    if unclear and not lines:
        return sql, "", unclear
    return sql, wrong + lines, problem or unclear


def checked_sql(question, schema, feature="text_to_sql", refresh=False, cache_info=None):
    """SQL that may run, or the reason there is none: (sql, problem). The dashboard and both evals use this.

    The LLM is asked at most twice: the second time it is told what was wrong. If filters nobody asked for are the only
    problem, code removes them instead (LL-39: told to remove two, the LLM removed one). A saved SQL is checked like a new one.
    problem: None, "unsafe", or an exception to show (NotAnswered: no number; QueryTimeout: a check took too long).
    """
    info = {} if cache_info is None else cache_info
    if reason := question_problem(question):
        return "", NotAnswered(reason)
    try:
        if problem := _month_without_year(question):
            return "", problem
        _asked_days(question)  # refuse before the AI is asked
        note, problem = _question_note(question)
        if problem:
            return "", problem
        sql = ask_llm_for_sql(question, schema, feature, refresh, info, note)
        written = " ".join(sql.split())  # before code fills in a stored name: that must not get into the prompt
        sql, wrong, problem = _check_sql(question, sql)
        if not wrong:
            return sql, problem
        info.pop("saved_at", None)  # what comes now is not the saved answer
        filters, without = _unasked_filters(question, sql)
        if filters and wrong == _remove_line(filters):  # nothing else is wrong
            without, _, left = _check_sql(question, without)
            return (without, None) if left is None and _same_question(question, sql, without) else (sql, problem)
        meaning = _check_meaning(question, sql)[1] is not None if sql != "CANNOT_ANSWER" else happiest_order(question)
        note += (f"Your last SQL was:\n{written}\n{wrong}" if meaning else
                 f"Your last SQL was wrong:\n{wrong}If no stored value fits, return CANNOT_ANSWER\n")
        again = ask_llm_for_sql(question, schema, feature, refresh=True, note=note)
        again, wrong, second = _check_sql(question, again)
        # Giving up, or changing anything else (such as dropping a filter, which counts too many tickets), answers nothing
        if again == "CANNOT_ANSWER" or (second is None and sql != "CANNOT_ANSWER" and not _same_question(question, sql, again)):
            return again, problem
        return again, second
    except (QueryTimeout, NotAnswered) as e:
        return "", e


def forget_answer(question):
    """Remove the saved SQL for this question, e.g. after a user reports it as wrong."""
    llm_cache.forget(OLLAMA_MODEL, SQL_OPTIONS, _sql_prompt(question, get_schema(), _question_note(question)[0]))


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
        llm_cache.save(feature, OLLAMA_MODEL, SQL_OPTIONS, _sql_prompt(question, schema, _question_note(question)[0]), sql)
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