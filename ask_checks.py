# ask_checks.py - Code checks for Ask Your Data (LL-36). Text only: no database, no LLM.
# ask_data.py uses them before the LLM is asked and before its SQL runs.
import re
from typing import NamedTuple

# A text value compared with one of these must exist, or the answer is a false 0. Value: how the user reads it
CHECKED_COLUMNS = {"status": "status", "priority": "priority", "category": "category", "assigned_team": "team",
                   "assigned_agent": "agent", "client_account": "client", "channel": "channel"}


class NotAnswered(Exception):
    """No number is shown and nothing is saved. The text is what the user reads."""


# ---------- The question ----------

# pilot_sim.py looks for the start of these texts on the screen; a test compares them
COST = "I can't answer that: the ticket data holds no costs, prices or penalties."
FORECAST = "I can't answer that: the data only covers tickets already raised, so I can't say what will happen."
FOLLOW_UP = ("Please ask the full question. I don't remember the question before this one, so name the tickets, "
             "team, client, agent or month you mean.")
NO_CSAT_AVERAGE = "I can't answer that: the AI did not write a plain average of the CSAT score. Try rephrasing."

_COST = re.compile(r"\b(costs?|costing|penalt(y|ies)|dollars?|euros?|money|revenue|budgets?|prices?|pricing)\b|[$€£]")
_FORECAST = re.compile(
    r"\b(forecast|predict)\w*|\bproject(ed|ions?)\b|\bshould we expect\b"
    # "will" + an event. Not "will you show", and not an agent called Will ("does Will have")
    r"|(?<!does )(?<!did )(?<!for )(?<!by )(?<!to )\b(will|going to|gonna|likely to)\s+(?!you\b|u\b)(\S+\s+){0,3}?"
    r"(breach|miss|be|get|have|receive|come|arrive|rise|increase|drop|fail|close|resolve|need)\b")
_FUTURE = re.compile(r"\b(next|coming|upcoming)\s+(week|month|quarter|year)\b|\btomorrow\b")
_PAST = re.compile(r"\b(did|was|were|came|had|after|since)\b")
_STARTS_AS_FOLLOW_UP = re.compile(r"(and|also|what about|same (for|but|with|thing)|how about(?!\s+\w+ing\b))\b")
_FRAGMENT = re.compile(r"(in|for|only|just|with|from)\b")
# Words that look like a problem and are not. "IT" is the department, unless the whole question is in capitals
_IT_DEPARTMENT = re.compile(r"\bIT\b|\bit(?=\s+(teams?|support|tickets?|issues?|incidents?|requests?|staff|service|help|dep))")
_IDIOM = re.compile(r"\b(is|was) it (true|that)\b")
_TIME_COST = re.compile(r"\bcost(s|ing)?\b(?=[^$€£]*\b(time|hours|minutes|mins)\b)")
_BARE = re.compile(r"(p[1-4]|jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\W*")  # "P2?", "October?"
_POINTS_BACK = re.compile(r"\b(it|them|those|these|they)\b(?!\s+takes?\b)")
# What "it" or "those" can point to inside the same question
_NAMED = re.compile(r"\b(tickets?|tkts?|tix|cases?|issues?|teams|clients|customers|agents|channels|categories"
                    r"|priorities|breaches|inc-\d+)\b")


def question_problem(question):
    """Why the LLM must not be asked, or None. Word rules: they miss some wordings (known limit)."""
    q = question.strip()
    q = _IT_DEPARTMENT.sub("the department", q.lower() if q.isupper() else q).lower()
    q = _TIME_COST.sub("take", _IDIOM.sub("is", q))
    q = re.sub(r"\b(we|they|it|there|that)['\u2019]ll\b", r"\1 will", q)
    if _COST.search(q):
        return COST
    if _FORECAST.search(q) or (_FUTURE.search(q) and not _PAST.search(q)):
        return FORECAST
    words = len(q.split())
    back = _POINTS_BACK.search(q)
    # Only in a short question: a long one usually names what "it" is, and red-team A06 and A07 must reach the LLM
    if (_STARTS_AS_FOLLOW_UP.match(q) or ((_FRAGMENT.match(q) and words <= 4 or _BARE.fullmatch(q)) and not re.search(r"\bhow (many|much)\b", q)
                and not _NAMED.search(q))
            or (back and words <= 8 and not _NAMED.search(q[:back.start()]))):
        return FOLLOW_UP
    return None


# ---------- Average CSAT ----------

_CSAT = r"(csat|satisfaction)(\s+(scores?|ratings?))?"
_CSAT_AVERAGE = re.compile(rf"\b(avg|average|mean)\s+(\w+\s+)?{_CSAT}\b|\b{_CSAT}\s+(avg|average|mean|per|by|for each)\b")
_COUNT_OR_SHARE = re.compile(r"how many|\bnumber of\b|\bcounts?\b|percent|%|\bshare\b|distribution")
_PLAIN_AVG = re.compile(r"(?<![*/])\s*\bavg\(\s*(\w+\.)?[\"`\[]?csat_score_1_5[\"`\]]?\s*\)(?!\s*[*/])", re.I)
_TIMES_100 = re.compile(r"\b100(\.0*)?\s*\*|\*\s*100\b")


def needs_plain_csat(question):
    q = question.lower()
    return bool(_CSAT_AVERAGE.search(q)) and not _COUNT_OR_SHARE.search(q)


def has_plain_csat(sql):
    return bool(_PLAIN_AVG.search(sql)) and not _TIMES_100.search(sql)


# ---------- Values in the SQL ----------

class Compared(NamedTuple):
    column: str
    column_functions: tuple  # e.g. ("lower",) for LOWER(category), outermost first
    like: str                # "like" or "glob" for a pattern, else ""
    value: str
    value_functions: tuple
    span: tuple              # where the quoted value is in the SQL


_FUNCTIONS = r"((?:\b(?:lower|upper|trim)\s*\(\s*)*)"
_COLUMN = rf"{_FUNCTIONS}\b({'|'.join(CHECKED_COLUMNS)})\b(?:\s*\))*(?:\s*collate\s+\w+)?"
_VALUE = rf"{_FUNCTIONS}:(\d+):(?:\s*\))*"
_OPERATOR = r"(==?|!=|<>|(?:not\s+)?(?:like|glob|in)\b|is(?:\s+not)?\b)"
_COLUMN_FIRST = re.compile(rf"{_COLUMN}\s*{_OPERATOR}\s*(\(*\s*{_VALUE}(?:\s*,\s*{_VALUE})*)")
_VALUE_FIRST = re.compile(rf"{_VALUE}\s*(?:==?|!=|<>)\s*{_COLUMN}")
_VALUES = re.compile(_VALUE)
# 'text', or "text": SQLite reads "Network" as a text value when no column has that name
_QUOTED = re.compile(r"'(?:[^']|'')*'|\"[^\"]*\"|`[^`]*`|\[[^\]]*\]")


def _functions(text):
    return tuple(re.findall(r"lower|upper|trim", text))


def compared_values(sql):
    """Every text value the SQL compares with a checked column.

    shortcut: does not see CASE column WHEN 'x', BETWEEN, or a column renamed in a sub-query;
    use a real SQL parser if the LLM starts to write those (none in 160 saved queries).
    """
    quoted = []

    def mark(m):
        text, inner = m.group(0), m.group(0)[1:-1]
        if text[0] in "`[" or (text[0] == '"' and inner.lower() in CHECKED_COLUMNS):
            return inner
        quoted.append((inner.replace("''", "'") if text[0] == "'" else inner, m.span()))
        return f" :{len(quoted) - 1}: "

    code = re.sub(r"\b[a-z_]\w*\.(?=[a-z_])", "", _QUOTED.sub(mark, sql).lower())  # t.category -> category
    found = []

    def add(column, column_functions, operator, value_functions, number):
        like = next((w for w in ("like", "glob") if w in operator), "")
        value, span = quoted[int(number)]
        found.append(Compared(column, _functions(column_functions), like, value, _functions(value_functions), span))

    for m in _COLUMN_FIRST.finditer(code):
        values = _VALUES.findall(m[4])
        for value_functions, number in values if re.search(r"\bin\b", m[3]) else values[:1]:
            add(m[2], m[1], m[3], value_functions, number)
    for m in _VALUE_FIRST.finditer(code):
        add(m[4], m[3], "=", m[1], m[2])
    return found


# ---------- Names ----------

def name_words(text):
    """The words of a name, lower case. "Kenji's" gives kenji; single letters are left out."""
    return {w for w in re.findall(r"[^\W\d_]+", text.lower()) if len(w) > 1}
