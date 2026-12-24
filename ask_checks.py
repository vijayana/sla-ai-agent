# ask_checks.py - Code checks for Ask Your Data (LL-36, LL-37). Text only: no database, no LLM.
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
COST = ("I can't answer that: the ticket data holds no costs, prices or penalties. "
        "Ask about ticket counts, times, SLA or CSAT, for example 'How many tickets breached in October?'")
FORECAST = ("I can't answer that: the data only covers tickets already raised, so I can't say what will happen. "
            "Ask about a past month, for example 'How many tickets breached in October?'")
FOLLOW_UP = ("Please ask the full question. I don't remember the question before this one, so name the tickets, "
             "team, client, agent or month you mean.")
NO_CSAT_AVERAGE = ("I can't answer that: the AI did not write a plain average of the CSAT score. "
                   "Ask for it by name, for example 'average CSAT score per team'")
BUSINESS_TIME = ("I can't answer that: the data holds clock time only, nights and weekends included, so I can't work out "
                 "business days or hours. Ask in normal days or hours, for example 'more than 3 days to resolve'")
UNASKED_FILTER = ("I can't answer that: the AI left out some tickets because of their status or SLA result, and your question "
                  "does not clearly ask for that. Say which tickets you mean, for example 'all tickets', "
                  "'tickets with status Resolved' or 'breached tickets'")
UNCLEAR_TIME = ("I can't answer that: it is not clear if you mean the time to the first reply or the time to resolve. "
                "Say which one, for example 'took more than 3 days to resolve'")
WRONG_TIME = ("I can't answer that: the AI did not compare the tickets with the time in your question. "
              "Ask for one time in minutes, for example 'took more than 4320 minutes to resolve'")
WRONG_HAPPIEST = ("I can't answer that: the AI did not rank by the average CSAT score. "
                  "Ask for the ranking, for example 'average CSAT score per client, lowest first'")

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
    if is_business_time(q):
        return BUSINESS_TIME
    words = len(q.split())
    back = _POINTS_BACK.search(q)
    # Only in a short question: a long one usually names what "it" is, and red-team A06 and A07 must reach the LLM
    if (_STARTS_AS_FOLLOW_UP.match(q) or ((_FRAGMENT.match(q) and words <= 4 or _BARE.fullmatch(q)) and not re.search(r"\bhow (many|much)\b", q)
                and not _NAMED.search(q))
            or (back and words <= 8 and not _NAMED.search(q[:back.start()]))):
        return FOLLOW_UP
    return None


# ---------- Times in the question ----------

_WORD_NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)} | {"a": 1, "an": 1}
_NUMBER = rf"(\d{{1,3}}(?:,\d{{3}})+|\d+(?:\.\d+)?|half(?:\s+an?)?|{'|'.join(_WORD_NUMBERS)})"
_UNIT = r"(minutes?|mins?|hours?|hrs?|h|days?|d|weeks?|wks?)\b"
_UNIT_MINUTES = {"m": 1, "h": 60, "d": 24 * 60, "w": 7 * 24 * 60}
_MORE = r"more than|over|longer than|greater than|slower than|above|exceed\w*|beyond|at least|>=?"
_LESS = r"less than|under|below|shorter than|faster than|quicker than|within|at most|up to|<=?"
_COMPARED_TIME = re.compile(rf"(\b(?:no|not)\s+)?(?:(?<!\w)({_MORE})|(?<!\w)({_LESS}))\s*{_NUMBER}\s*(?:(?:full|whole)\s+)?-?{_UNIT}(?!\s+(?:ago|old)\b)")
_TIME_OR_MORE = re.compile(rf"\b{_NUMBER}\s*(?:(\+)\s*{_UNIT}|{_UNIT}\s*(?:(\+)|or\s+(more|longer|over|above|less|under|shorter|faster|quicker)\b))")
_BETWEEN_TIMES = re.compile(rf"\b(?:between|from)\s+{_NUMBER}\s*(?:{_UNIT})?\s*(?:and|to|-)\s*{_NUMBER}\s*{_UNIT}")
_NOT = re.compile(r"\b(not|never|(did|was|were|is|are|has|have)n['\u2019]?t|failed to)\b(?!.*\b(and|but|that|which|who)\b)")

_BUSINESS_UNIT = r"((business|working|work)[\s-]+(days?|hours?|hrs?|weeks?)|weekdays)\b"
_LONGER_THAN_BUSINESS = re.compile(rf"(?<!\w)({_MORE}|{_LESS})\s*{_NUMBER}\s+(full\s+)?{_BUSINESS_UNIT}")
_NUMBER_OF_BUSINESS = re.compile(rf"(?<!last )(?<!past )(?<!previous )\b{_NUMBER}\s+(full\s+)?{_BUSINESS_UNIT}")
_BUSINESS = re.compile(r"(?<!on )(?<!during )(?<!outside )\b(business|working|work)[\s-]+(days?|hours?|hrs?)\b"
                       r"|\b(excluding|without|not counting)\s+weekends?\b")
_CREATED = re.compile(r"\b(created|raised|logged|opened|submitted|arrived|came in|come in|got|received)\b")
_LENGTH_OF_TIME = re.compile(r"\b(time|long|average|avg|took|takes?|resol\w*|respon\w*|repl(y|ies|ied)|fix\w*|clos\w*)\b")


def is_business_time(q):
    """Is a length of time counted in business days? Not: tickets created on weekdays, which the data can answer."""
    if _LONGER_THAN_BUSINESS.search(q):
        return True
    return not _CREATED.search(q) and bool(_NUMBER_OF_BUSINESS.search(q) or _BUSINESS.search(q) and _LENGTH_OF_TIME.search(q))


def _minutes(number, unit):
    n = 0.5 if number.startswith("half") else _WORD_NUMBERS.get(number) or float(number.replace(",", ""))
    return n * _UNIT_MINUTES[unit[0]]


def wanted_times(question):
    """{(">" or "<", minutes)}: "more than 3 days" gives (">", 4320). ">" also stands for "at least".

    shortcut: number words only up to ten, and one unit ("1 day and 6 hours" is not added up); such a question is
    refused or not checked. Use a date parser if people write those.
    """
    q, found = " ".join(question.lower().split()), set()
    for m in _COMPARED_TIME.finditer(q):
        # "not fixed within 3 days" means more than 3 days
        flip = bool(m[1]) != bool(_NOT.search(" ".join(q[:m.start()].split()[-5:])))
        found.add((">" if bool(m[2]) != flip else "<", _minutes(m[4], m[5])))
    for m in _TIME_OR_MORE.finditer(q):
        found.add(("<" if m[6] in ("less", "under", "shorter", "faster", "quicker") else ">", _minutes(m[1], m[3] or m[4])))
    for m in _BETWEEN_TIMES.finditer(q):
        found |= {(">", _minutes(m[1], m[2] or m[4])), ("<", _minutes(m[3], m[4]))}
    return found


_REPLY = re.compile(r"\b(respon\w+|repl(y|ies|ied)|acknowledg\w*|answered|first (contact|touch))\b")
_RESOLVE = re.compile(r"\b(resol\w*|solv\w*|fix\w*|clos\w*|complet\w*|finish\w*|done)\b")
_TOOK = re.compile(r"\b(took|takes?|taken|taking|need(ed|s)?|lasted|ran|spent)\b")  # "took 3 days" is time to resolve


def time_column(question):
    """The column the time in the question is about, or None if that is not clear."""
    q = question.lower()
    reply, resolve = bool(_REPLY.search(q)), bool(_RESOLVE.search(q))
    if reply == resolve and (reply or not _TOOK.search(q)):
        return None
    kind = "response" if reply else "resolution"
    return f"{kind}_sla_target_mins" if re.search(r"\btargets?\b", q) else f"actual_{kind}_mins"


# ---------- Times in the SQL ----------

_SLA_COLUMNS = {"response_sla_status", "resolution_sla_status", "overall_sla_compliance"}
FILTER_COLUMNS = {"status"} | _SLA_COLUMNS
_TIME_COLUMN = r"((?:actual_(?:response|resolution)|(?:response|resolution)_sla_target)_mins)"
_SCALED = rf"\b{_TIME_COLUMN}((?:\s*[*/]\s*[\d.]+)*)"
_SUM = r"([\d.(][\d.\s*/+()-]*)"
_TIME_FIRST = re.compile(rf"{_SCALED}\s*(<=|>=|<>|!=|==?|<|>)\s*{_SUM}")
_TIME_LAST = re.compile(rf"(?<![\w.]){_SUM}(<=|>=|<|>)\s*{_SCALED}")
_TIME_BETWEEN = re.compile(rf"{_SCALED}\s+between\s+{_SUM}\s*\band\s+{_SUM}")
_JULIANDAY = re.compile(r"julianday\(\s*(resolved_at|first_response_at)\s*\)\s*-\s*julianday\(\s*created_at\s*\)")


def plain_sql(sql):
    """(SQL in lower case with one space, no table prefix, and :0: for each quoted value; the values)."""
    values = []

    def mark(m):
        inner = m[0][1:-1]
        if m[0][0] != "'" and re.fullmatch(r"[a-z_0-9]+", inner) and ("_" in inner or inner in CHECKED_COLUMNS):
            return inner  # a quoted column name
        values.append(m[0])
        return f":{len(values) - 1}:"

    code = _QUOTED.sub(mark, sql)
    return re.sub(r"\b[a-z_]\w*\.(?=[a-z_])", "", " ".join(code.lower().split())).rstrip("; "), values


def uses_time(sql):
    return bool(re.search(r"\bactual_(response|resolution)_mins\b|\bjulianday\(", plain_sql(sql)[0]))


def sql_times(sql, number):
    """{(column, ">", "<" or "=", minutes)} for every time the SQL compares with a number.
    number: works out a sum such as "3 * 60" the way SQLite does, or gives None."""
    code = _JULIANDAY.sub(lambda m: f"actual_{'resolution' if m[1] == 'resolved_at' else 'response'}_mins / 1440.0", plain_sql(sql)[0])
    code = re.sub(rf"\bcast\(\s*{_TIME_COLUMN}\s+as\s+(?:real|float)\s*\)", r"\1 * 1.0", code)
    code = re.sub(rf"(?<!\w)\(\s*({_SCALED})\s*\)", r"\1", code)
    found = set()

    def add(column, scale, direction, amount):
        while amount.count(")") > amount.count("("):  # a bracket that was opened before the column
            amount = amount.rstrip()[:-1] if amount.rstrip().endswith(")") else amount.replace(")", "", 1)
        value = number(amount)
        # Whole-number columns: SQLite cuts the decimals of 100 / 60, so the comparison is not exact
        if value is None or (scale and column != "actual_resolution_mins" and "." not in scale):
            found.add((column, "?", None))
            return
        for sign, n in re.findall(r"([*/])\s*([\d.]+)", scale):
            value = value / float(n) if sign == "*" else value * float(n)
        found.add((column, direction, round(value, 6)))

    for m in _TIME_BETWEEN.finditer(code):
        add(m[1], m[2], ">", m[3])
        add(m[1], m[2], "<", m[4])
    for m in _TIME_FIRST.finditer(code):
        add(m[1], m[2], m[3][0] if m[3] not in ("<>", "!=") else "?", m[4])
    for m in _TIME_LAST.finditer(code):
        add(m[3], m[4], {"<": ">", ">": "<"}[m[2][0]], m[1])
    return {t for t in found if t[2] != 0}  # "> 0" only leaves out tickets without a time


# ---------- The parts of a query ----------

class Query(NamedTuple):
    before: str   # up to WHERE
    parts: list   # the conditions that AND joins
    after: str    # GROUP BY and what follows


def take_apart(sql):
    """A Query, or None if the SQL has more than one SELECT, a join, HAVING, or AND mixed with OR."""
    code, values = plain_sql(sql)
    if len(re.findall(r"\bselect\b", code)) != 1 or re.search(r"\b(having|union|join)\b|\bfrom \w+( \w+)? ?,", code):
        return None
    m = re.fullmatch(r"(.*?)(?: where (.*?))?((?: group by | order by | limit ).*)?", code)

    def back(text):
        return re.sub(r":(\d+):", lambda v: values[int(v[1])], text).strip()

    parts, depth, last, either = [], 0, 0, False
    where = m[2] or ""
    for t in re.finditer(r"[()]|\b(?:and|or)\b", where):
        if t[0] in "()":
            depth += 1 if t[0] == "(" else -1
        elif depth == 0 and t[0] == "or":
            either = True
        elif depth == 0:
            parts.append(where[last:t.start()])
            last = t.end()
    parts.append(where[last:])
    if either and len(parts) > 1:
        return None
    return Query(back(m[1]), [back(p) for p in parts if p.strip()], back(m[3] or ""))


def columns_in(text):
    """Words outside quotes: the column names, and SQL words that do no harm in a comparison of two parts."""
    return set(re.findall(r"[a-z_][a-z_0-9]*", re.sub(r":\d+:", " ", plain_sql(text)[0])))


def calculation(sql, times=False):
    """What is counted or averaged, per what, in which order. times: leave out numbers, which a second try may correct."""
    code = plain_sql(sql)[0]
    sums = sorted(re.findall(r"\b(?:avg|min|max|sum|count)\([^()]*\)", code))
    limit = re.search(r"\blimit (\d+)", code)
    group = re.search(r"\bgroup by (.*?)(?= order by | limit |$)", code)
    if times:
        sums = [re.sub(r"[\d.*/+\s]", "", s) for s in sums]
    return sums, group and group[1], " desc" in code, limit[1] if limit and limit[1] != "100" else None


# ---------- A status or SLA filter nobody asked for ----------

_SLA_WORDS = re.compile(r"\b(slas?|breach\w*|violat\w*|fail\w*|late|delay\w*|overdue|miss(ed|es|ing)?|met|risk|on[ -]time|in time|complian\w*)\b")
_STATUS_WORDS = re.compile(r"\b(status|open|unresolved|unfinished|ongoing|active|outstanding|progress|pending|waiting|vendor"
                           r"|(not|n['\u2019]t)( yet)?( been)? (resolved|closed|done|finished|completed))\b")
# None of these can be the reason for a status or SLA filter. With any other word, only the user knows: "resolved",
# "closed" and "done" are left out on purpose, because "how fast was it resolved" is about all finished tickets
_PLAIN_WORDS = set("""a an the of for in on by to and or is was are were be been it its we us our i me my you did do does has have had
get got give gave gives take took takes taken needed need lasted ran what whats which who whose how long much many any each per every
all with from at as than that this show list tell please pls count number more less over under above below between within least most
time times min mins minute minutes hour hours hr hrs day days week weeks avg average mean typical fastest quickest shortest slowest
longest highest lowest best worst max maximum minimum fast slow quick first last initial reply replies respond response responses
resolution resolve solve solved fix fixes fixed one two three four five six seven eight nine ten half
ticket tickets tkt tkts tix case cases issue issues team teams agent agents client clients customer customers channel channels
category categories priority priorities month year came come raised created so far overall total""".split())
_MONTH = re.compile(r"(jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)(uary|ruary|ch|il|ust|ember|tember|ober)?")


def named_filters(question):
    """The status and SLA columns that the question itself asks to filter on."""
    q = question.lower()
    return (_SLA_COLUMNS if _SLA_WORDS.search(q) else set()) | ({"status"} if _STATUS_WORDS.search(q) else set())


def only_plain_words(question, names):
    """names: words of stored teams, agents and so on, lower case."""
    return all(w in _PLAIN_WORDS or w in names or _MONTH.fullmatch(w) or re.fullmatch(r"p[1-4]|\d+[a-z]{0,2}", w)
               for w in re.findall(r"[a-z0-9]+", question.lower()))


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


def asks_happiest(question):
    q = question.lower()
    return bool(re.search(r"\b(un)?happiest\b", q)) and not _COUNT_OR_SHARE.search(q)


def ranks_by_csat(question, sql):
    """Does the SQL rank by plain average CSAT, over all scores, with the group that was asked for on top?"""
    query, asked = take_apart(sql), set(re.findall(r"\b(?:un)?happiest\b", question.lower()))
    if query is None or len(asked) != 1 or not has_plain_csat(sql) or "group by" not in query.after:
        return False
    if any("csat_score_1_5" in p and not p.endswith("is not null") for p in query.parts):
        return False
    order = re.search(r"\border by (.+?)( asc| desc)?(?= limit |$|,)", query.after)
    names = re.findall(r"\bcsat_score_1_5\s*\)(?:\s*,\s*\d+\s*\))?\s*(?:as\s+)?(\w+)", query.before)
    return bool(order) and (order[1] in names or "csat_score_1_5" in order[1]) and (order[2] == " desc") == ("happiest" in asked)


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
