# ask_checks.py - Code checks for Ask Your Data (LL-36, LL-37, LL-38). Text only: no database, no LLM.
# ask_data.py uses them before the LLM is asked and before its SQL runs.
import re
from datetime import date, timedelta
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
            "Ask about a past month, for example 'How many tickets breached in October?' "
            "For open tickets that are close to their target, see the Breach Risk tab.")
FOLLOW_UP = ("Please ask the full question. I don't remember the question before this one, so name the tickets, "
             "team, client, agent or month you mean.")
NO_CSAT_AVERAGE = ("I can't answer that: the AI did not write a plain average of the CSAT score. "
                   "Ask for it by name, for example 'average CSAT score per team'")
BUSINESS_TIME = ("I can't answer that: the data holds clock time only, nights and weekends included, so I can't work out "
                 "business days or hours. Ask in normal days or hours, for example 'more than 3 days to resolve'")
UNASKED_FILTER = ("I can't answer that: the AI left out some tickets, and your question does not clearly ask for that. "
                  "Say which tickets you mean, for example 'all tickets', "
                  "'tickets with status Resolved' or 'breached tickets'")
NO_YEAR = ("I can't answer that: the data holds '{}' in more than one year. "
           "Say the year too, for example 'October 2026'")
UNCLEAR_TIME = ("I can't answer that: it is not clear if you mean the time to the first reply or the time to resolve. "
                "Say which one, for example 'took more than 3 days to resolve'")
CLOCK = ("I can't answer that: the AI counted from today's date, and the ticket data can be older than that. "
         "Ask with exact dates, for example 'tickets from 1 to 15 November 2026'")
UNCLEAR_DAYS = ("I can't answer that: I can't read for certain which days you mean. "
                "Ask about one range of days and no other date, for example 'tickets created from 1 to 15 October 2026'")
BAD_DAYS = ("I can't answer that: one of the days does not exist, or the first day is after the last. "
            "Check the days and give the year, for example 'from 1 to 15 October 2026'")
WHICH_YEAR = ("I can't answer that: no ticket in the data shows which year you mean. "
              "Say the year too, for example 'from 1 to 15 October 2026'")
WHICH_DATE = ("I can't answer that: it is not clear if you mean the day a ticket was created or the day it was resolved. "
              "Ask for one, for example 'tickets created from 1 to 15 October 2026' or 'tickets resolved from 1 to 15 October 2026'")
DAYS_NOT_SET = ("I can't answer that: the AI wrote a query that I can't limit to your days for certain. "
                "Ask in a simpler way, for example 'how many tickets were created from 1 to 15 October 2026'")
UNCLEAR_LENGTH = ("I can't answer that: I can't read for certain which length of time you mean. "
                  "Say it with a number and 'more than' or 'less than', for example 'took more than 3 days to resolve'")
WRONG_TIME = ("I can't answer that: the AI did not compare the tickets with the time in your question. "
              "Ask for one time in minutes, for example 'took more than 4320 minutes to resolve'")
WRONG_HAPPIEST = ("I can't answer that: the AI did not rank by the average CSAT score. "
                  "Ask for the ranking, for example 'average CSAT score per client, lowest first'")
DROPPED = ("I can't answer that: the AI left out a part of your question or read it in another way: {}. "
           "Ask with the full name, for example 'open tickets in category Network & Connectivity'")
UNCLEAR_STATUS = ("I can't answer that: it is not clear which status you mean. "
                  "Ask for one kind of ticket at a time, for example 'how many tickets are open' or 'how many tickets are closed'")
WRONG_STATUS = ("I can't answer that: the AI did not pick the tickets with the right status. "
                "Say which tickets you mean, for example 'tickets that are not Resolved or Closed' or 'tickets with status Closed'")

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

_UNITS = "one two three four five six seven eight nine".split()
_WORD_NUMBERS = {w: n for n, w in enumerate(_UNITS + "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 1)}
for _n, _ten in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2):
    _WORD_NUMBERS |= {_ten: 10 * _n} | {f"{_ten}{gap}{w}": 10 * _n + n for n, w in enumerate(_UNITS, 1) for gap in "- "}
_WORD_NUMBERS |= {"a": 1, "an": 1}
_NUMBER = rf"(\d{{1,3}}(?:,\d{{3}})+|\d+(?:\.\d+)?|(?:half(?:\s+an?)?|{'|'.join(sorted(_WORD_NUMBERS, key=len, reverse=True))})\b)"
_UNIT = r"(minutes?|mins?|hours?|hrs?|h|days?|d|weeks?|wks?)\b"
_UNIT_MINUTES = {"m": 1, "h": 60, "d": 24 * 60, "w": 7 * 24 * 60}
_HALF = r"(\s+and\s+a\s+half)?"
# Every length of time, whatever the words around it. Not the 3 of "2-3 days"
_AMOUNT = re.compile(rf"(?<![\w.,/-]){_NUMBER}{_HALF}\s*(\+)?\s*(?:(?:full|whole)\s+)?-?{_UNIT}{_HALF}")
_BETWEEN_TIMES = re.compile(rf"\b(?:between|from)\s+{_NUMBER}\s*(?:{_UNIT})?\s*(?:and|to|-)\s*{_NUMBER}\s*{_UNIT}")
_NOT_A_LENGTH = re.compile(r"\b(last|previous|next|first|the past)\s*$")  # "in the last 3 days" is a date
_MORE = r"more|over|longer|greater|slower|above|exceed\w*|beyond|at least|>=?"
_LESS = r"less|under|below|shorter|faster|quicker|within|at most|up to|<=?"
_COMPARES = re.compile(rf"(?<!\w)(?:({_MORE})|({_LESS}|in))(?:\s+than)?\s*$")
_COMPARES_LOOSELY = re.compile(rf"(?<!\w)(?:({_MORE})|({_LESS}))\s+(?!(?:to|by|or|and|at|on|for)\b)[a-z]{{2,5}}\s*$")  # "more then"
_OR_MORE = re.compile(r"\s*(?:(\+)|or\s+(?:(more|longer|over|above)|less|under|shorter|faster|quicker)\b)")
_NO = r"(?:not|never|failed to|(?:did|do|does|was|were|is|are|has|have|could)n['\u2019]?t)"
_ANY_NO = re.compile(rf"\b(?:{_NO}|no|none|nobody|nothing|without|un(?:answered|resolved|solved|fixed|closed|finished))\b")
_DONE = r"(?:repl\w+|respon\w+|answer\w*|resol\w+|solv\w+|solution|fix\w*|clos\w+|complet\w+|finish\w*|done)"
_NOT_DONE = re.compile(rf"(?:\b(?:no|without)(?:\s+(?:a|an|any|first))*\s+{_DONE}|\b{_NO}(?:\s+(?:yet|been|be|get|got|have|receive|a|an|any|first|{_DONE}))*"
                       r"|\bun(?:answered|resolved|solved|fixed|closed|finished))\s*$")
_DID_NOT_TAKE = re.compile(rf"\b{_NO}\s+(?:take|taken|need|last|run|spend)\s*$")

_BUSINESS_UNIT = r"((business|working|work)[\s-]+(days?|hours?|hrs?|weeks?)|weekdays)\b"
_LONGER_THAN_BUSINESS = re.compile(rf"(?<!\w)({_MORE}|{_LESS})(\s+th[ae]n)?\s*{_NUMBER}\s+(full\s+)?{_BUSINESS_UNIT}")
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


def _minutes(number, unit, half=False):
    n = 0.5 if number.startswith("half") else _WORD_NUMBERS.get(number) or float(number.replace(",", ""))
    return (n + 0.5 * bool(half)) * _UNIT_MINUTES[unit[0]]


def _direction(before, after):
    """">" (longer), "<" (shorter) or None (not clear) for a length of time, from the words just before and after it."""
    if m := _OR_MORE.match(after):
        sign = ">" if m[1] or m[2] else "<"
    elif m := _COMPARES.search(before) or _COMPARES_LOOSELY.search(before):
        sign, before = ">" if m[1] else "<", before[:m.start()]
    else:
        return None
    if re.search(r"\b(no|not)\s*$", before) or _DID_NOT_TAKE.search(before):  # "no more than", "did not take more than"
        return "<" if sign == ">" else ">"
    if not _ANY_NO.search(re.split(r"\b(?:and|but|that|which|who)\b", before)[-1]):
        return sign
    if sign == "<" and _NOT_DONE.search(before) or sign == ">" and re.search(r"\bfor\s*$", before):
        return ">"  # "no reply within 1 hour", "no reply for more than 1 hour"
    return None


def wanted_times(question):
    """{(">", "<" or None, minutes)}: "more than 3 days" gives (">", 4320). ">" also stands for "at least".
    None means that the words do not say it for certain. Then only the user knows, and code must not guess."""
    q, found = " ".join(question.lower().split()), set()
    for m in _BETWEEN_TIMES.finditer(q):
        unclear = _ANY_NO.search(q[:m.start()])
        found |= {(None if unclear else ">", _minutes(m[1], m[2] or m[4])), (None if unclear else "<", _minutes(m[3], m[4]))}
    q = _BETWEEN_TIMES.sub(lambda m: "#" * len(m[0]), q)
    amounts = []  # [start, end, minutes, unit, "+"]
    for m in _AMOUNT.finditer(q):
        minutes, unit = _minutes(m[1], m[4], m[2] or m[5]), _UNIT_MINUTES[m[4][0]]
        if amounts and unit < amounts[-1][3] and re.fullmatch(r"\s*(and|,)?\s*", q[amounts[-1][1]:m.start()]):
            amounts[-1][1:4] = m.end(), amounts[-1][2] + minutes, unit  # "1 day and 6 hours"
        else:
            amounts.append([m.start(), m.end(), minutes, unit, m[3] or ""])
    for start, end, minutes, _, plus in amounts:
        if _NOT_A_LENGTH.search(q[:start]) or re.match(r"\s+(ago|old)\b", q[end:]):
            continue
        sign = _direction(q[:start], plus + q[end:])
        if sign or not re.match(r"an?\b", q[start:]):  # "tickets a day" is not a length of time
            found.add((sign, minutes))
    return found


_REPLY = re.compile(r"\b(respon\w+|repl(y|ies|ied)|acknowledg\w*|(un)?answered|first (contact|touch))\b")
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
_SUM = r"(\(*\s*[\d.][\d.\s*/+()-]*)"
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
        elif depth == 0 and not re.search(r"\bbetween\b(?!.*\band\b)", where[last:t.start()]):  # not the AND of BETWEEN x AND y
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


# ---------- What everyday status words mean (LL-38) ----------

# The only place for these meanings: the hint for the LLM and the check of its SQL both use them
OPEN = "status NOT IN ('Resolved', 'Closed')"
FINISHED = "status IN ('Resolved', 'Closed')"
_EXACT = {"resolve": "status = 'Resolved'", "close": "status = 'Closed'"}

_NOT = r"(?:\b(?:not|never|neither|yet to|no longer|(?:are|is|was|were|have|has|had|did|do|does)nt)|n['\u2019]t)"
_END = r"(?:resolved?|solved?|closed?|completed?|finish(?:ed)?|done)\b"
_NOT_OPEN = re.compile(rf"{_NOT}(?:\s+still)?\s+open\b")
_NOT_FINISHED = re.compile(rf"{_NOT}(?:\s+(?:yet|been|be|being|get|got|have))*\s+({_END}(?:(?:\s*,\s*|\s+(?:or|nor|and)\s+)+{_END})*)(?:\s+yet\b)?")
_OPEN_VERB = re.compile(r"\bdid(?:\s+(?!(?:have|get|leave|keep)\b)\w+){1,3}\s+open\b|\b(?:please|need to|want to)\s+open\b|\bopen\s+an?\b"
                        r"|\bhow long\b.*\bopen\b|\bstay(?:s|ed)?\s+open\b")
_NOT_DONE_WORDS = r"\b(?:unresolved|unsolved|unfinished|unclosed|incomplete(?!\s+(?:data|details?|info|information|records?|forms?|fields?)\b))\b"
# "Active" is about tickets, not "active directory", "active clients", "the agents are active" or "the most active client"
_TICKETS = r"(?:tickets?|tkts?|tix|cases?|issues?|incidents?|requests?)\b"
_PEOPLE = r"(?:agents?|clients?|customers?|accounts?|users?|people|staff|teams?|channels?|categor(?:y|ies)|members?)"
_ACTIVE = (rf"(?<!\bhow )(?<!\bleast )(?<!\bmost )(?<!\bmore )(?<!\bless )\bactive\b(?!\s+directory\b)(?!\s+{_PEOPLE}\b)"
           rf"|\bactive(?=\s+(?:(?!(?:on|in|for|by|with|at|and|directory)\b)\w+\s+){{0,2}}{_TICKETS})")
_ACTIVE_PEOPLE = re.compile(rf"\b{_PEOPLE}\s+(?:is|are|was|were)\s+(?:(?:still|currently)\s+)?active\b")
_OPEN_WORDS = re.compile(rf"{_ACTIVE}|{_NOT_DONE_WORDS}|\bongoing\b|\bbacklog\b"
                         r"|\bopen\b|\boutstanding\b|\bstill\s+(?:being\s+)?work(?:ed|ing)\s+on\b|\bbeing\s+worked\s+on\b")
_FINISHED_WORDS = re.compile(r"\b(?:completed|finished|done|solved)\b|\bdid(?:\s+\w+){1,6}?\s+(?:complete|finish|solve)\b")
_EXACT_WORDS = re.compile(r"\b(resolve|close)d\b|\bdid(?:\s+\w+){1,6}?\s+(resolve|close)\b")
_NARROWER = re.compile(r"\b(in[ -]progress|pending|vendor|waiting|on hold)\b")
_LEFT_OUT = re.compile(rf"(?:{_NOT}|\b(?:no|without|except|excluding|exclude|besides|other than|clear(?:ed)?))(?:\W+\w+){{0,3}}\W*$")
_ASKS_TIME = re.compile(r"\b(times?|long\w*|fast\w*|quick\w*|slow\w*|short\w*|speed|duration|took|takes?|taken|taking|mins?|minutes?|within|late|when)\b")
_IN_TIME = re.compile(r"\s*(within|on time|in time|late|before|after)\b")


def _about_resolution_time(q):
    return bool(_ASKS_TIME.search(q) or wanted_times(q)) and not (_REPLY.search(q) and "resolution" not in q)


def status_meaning(question):
    """(the user's word, the tickets it means as SQL), or None without such a word. SQL "" means: not clear, do not guess.
    shortcut: only the words above. "In the queue" or "fixed" give None; add a word when users report it."""
    q = " ".join(question.lower().split())
    if re.search(r"\binc-?\d", q):  # one ticket: its status is the answer, not the filter
        return None
    found, unclear, time = {}, False, _about_resolution_time(q)  # found: {SQL: word}

    def take(pattern, sql):
        nonlocal q, unclear
        for m in pattern.finditer(q):
            unclear |= bool(_LEFT_OUT.search(re.split(r"\b(?:and|but|that|which|who)\b", q[:m.start()])[-1]))
            found.setdefault(sql or _EXACT[m[1] or m[2]], m[0])
        q = pattern.sub("#", q)

    if m := _NOT_OPEN.search(q):
        found[FINISHED], q = m[0], _NOT_OPEN.sub("#", q)
    for m in _NOT_FINISHED.finditer(q):
        if wanted_times(q) and time or _IN_TIME.match(q[m.end():]):  # "not closed within 3 days" is about time
            return None
        unclear |= bool(re.search(r"\bstatus( is| was)?\s*$", q[:m.start()])) and " " not in m[1]  # "status is not Closed"
        found.setdefault(OPEN, m[0])
    q = _ACTIVE_PEOPLE.sub("#", _OPEN_VERB.sub("#", _NOT_FINISHED.sub("#", q)))
    if not (time and re.search(_NOT_DONE_WORDS, q) and wanted_times(q)):
        take(_OPEN_WORDS, OPEN)
    if not time:
        take(_FINISHED_WORDS, FINISHED)
        take(_EXACT_WORDS, None)
        if set(_EXACT.values()) <= set(found):  # "closed or resolved"
            words = " and ".join(found.pop(sql) for sql in _EXACT.values())
            found.setdefault(FINISHED, words)
    if not found:
        return None
    word, sql = next((w, s) for s, w in found.items())
    return word, "" if unclear or len(found) > 1 or _NARROWER.search(q) else sql


# ---------- Conditions named next to a status word (LL-38, number 16) ----------

# Part of a stored name, but too general to be sure that the name is meant
_GENERAL = set("support operations customer service services team account compliance alert live".split())
_SHORT = {"infrastructure": "infra", "database": "db", "dba": "db", "engineering": "eng"}
_FILLERS = r"(?:\s+(?:the|any|from|for|in|by|of|on|via|with|are|is|to|assigned|those|tickets))*"
_LEFT_OUT_NAME = re.compile(rf"(?:{_NOT}|\b(?:except|excluding|exclude|besides|other than|without|non)){_FILLERS}[\s-]*$")


def _phrases(column, value, ordinary):
    """Patterns for the ways to write a stored value: in full, and each word that is not too general."""
    if column == "priority" and (m := re.fullmatch(r"p(\d) - (\w+)", value.lower())):
        prio = r"prio(?:rity)?"
        return [rf"p-?{m[1]}", rf"{prio}\W*{m[1]}", rf"{m[2]}\W+{prio}", rf"{prio}\W+{m[2]}"] + ["critical"] * (m[2] == "critical")
    words = ["operations" if w == "ops" else w for w in re.findall(r"[^\W_]+", value.lower())]  # as in named_values
    if column in ("client_account", "assigned_agent"):  # free text: a client called "Open Bank" must not catch "open"
        single = [w for w in (words[:1] if column == "client_account" else words)
                  if len(w) > 1 and w not in ordinary | _GENERAL | _PLAIN_WORDS and not status_meaning(w)]
    else:
        single = [w for w in words if len(w) > 1 and w not in _GENERAL]
    single += [_SHORT[w] for w in single if w in _SHORT]
    return [r"\W+".join(map(re.escape, words))] + [re.sub(r"(?<=[^s])s$", "s?", w) + (r"(?!\s+to\b)" if w == "access" else "") for w in single]


def named_values(question, stored, ordinary):
    """[(the user's word, [(column, values, left out)])]: what the question names, and each way to read it.
    stored: {column: values}. shortcut: a misspelled name is not found; compare loosely when users report it."""
    q = " ".join(question.lower().split())
    q = re.sub(r"\bops\b", "operations", re.sub(r"\bsec[ -]ops\b", "secops", _NOT_FINISHED.sub("#", _NOT_OPEN.sub("#", q))))
    patterns, found = {}, []
    for column, values in stored.items():
        for value in values:
            for p in _phrases(column, value, ordinary):
                patterns.setdefault(p, {}).setdefault(column, set()).add(value)
    for p in sorted(patterns, key=len, reverse=True):  # "cloud operations" before "cloud"
        pattern = re.compile(rf"(?<!\w)({p})(?:['\u2019]?s)?(?!\w)")
        if m := pattern.search(q):
            before = re.split(r"\b(?:and|but|that|which|who)\b", q[:m.start()])[-1]
            # "Not raised by email" or "no reply for network": which one is left out? Then both ways are fine, but not neither
            signs = [True] if _LEFT_OUT_NAME.search(before) else [False, True] if _LEFT_OUT.search(before) else [False]
            found.append((m[1], [(column, values, sign) for column, values in patterns[p].items() for sign in signs]))
            q = pattern.sub("#", q)
    return found


# ---------- A filter nobody asked for ----------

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


_MONTH_NAMED = re.compile(rf"(?<!\w)(?!may\b){_MONTH.pattern}(?!\w)|\b(?:in|for|of|since|during|from|until|to|and|last|this)\s+(may)\b")
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def months_without_year(question):
    """[(the month as written, "01" to "12")], or [] if the question also holds a year.
    shortcut: one year covers every month in the question; ask per month when users compare months of two years."""
    q = question.lower()
    if re.search(r"\b(19|20)\d\d\b", q):
        return []
    return [(name, f"{_MONTHS.index(name[:3]) + 1:02d}") for m in _MONTH_NAMED.finditer(q) for name in [m[3] or m[0]]]


def named_filters(question):
    """The status and SLA columns that the question itself asks to filter on."""
    q = question.lower()
    return (_SLA_COLUMNS if _SLA_WORDS.search(q) else set()) | ({"status"} if _STATUS_WORDS.search(q) or status_meaning(q) else set())


def only_plain_words(question, names):
    """names: words of stored teams, agents and so on, lower case."""
    return all(w in _PLAIN_WORDS or w in names or _MONTH.fullmatch(w) or re.fullmatch(r"p[1-4]|\d+[a-z]{0,2}", w)
               for w in re.findall(r"[a-z0-9]+", question.lower()))


def understood(question, names):
    """Is every word plain, a name, or about status or SLA? Only then code can say that a filter was not asked for:
    "laptop tickets" may well mean a category (LL-39)."""
    q, meaning = " ".join(question.lower().split()), status_meaning(question)
    if meaning:
        q = q.replace(meaning[0], " ")
    return only_plain_words(_STATUS_WORDS.sub(" ", _SLA_WORDS.sub(" ", q)), names)


# ---------- Dates (LL-40) ----------

DATE_COLUMNS = {"created_at", "first_response_at", "resolved_at"}
# Not plain, but no reason for a date filter either. With any other unknown word the filter stays: "octber", "recent"
_NOT_A_DATE = set("""csat score scores rating ratings satisfaction percentage percentages percent pct rate rates share id ids top bottom there still
through meaning answer name number just happiest unhappiest happy unhappy busiest closed resolved finished completed done breaches sla""".split())
_PER_PERIOD = re.compile(r"\b(per|by|each|every|which|what|a)\s+(day|week|month|quarter|year)\b")
_PERIOD = re.compile(rf"\b(day|week|month|quarter|year)s?\b|\b{_MONTH.pattern}\b|\d")


def no_date_asked(question, names):
    """Is it certain that the question asks for no date or period? Any doubt gives False, and the filter stays."""
    q = " ".join(question.lower().split())
    if not understood(q, names | _NOT_A_DATE):
        return False
    q = _AMOUNT.sub(lambda m: m[0] if _NOT_A_LENGTH.search(q[:m.start()]) or re.match(r"\s+(ago|old)\b", q[m.end():]) else "#", q)
    return not _PERIOD.search(re.sub(r"\bp[1-4]\b|\btop \d+\b", "#", _PER_PERIOD.sub("#", q)))


def is_date_filter(part):
    """Does this condition limit one date column? Not "has an end" (IS NOT NULL) and not a length of time."""
    code = plain_sql(part)[0]
    return len(columns_in(part) & DATE_COLUMNS) == 1 and not re.search(r"\bis (not )?null\b|\bjulianday\b|_mins\b", code)


def uses_clock(sql):
    """Does the SQL ask what day it is today? A date function without a date does so too."""
    code, values = plain_sql(sql)
    return (any(v[1:-1].strip().lower() == "now" for v in values)
            or bool(re.search(r"\bcurrent_(date|time|timestamp)\b|\b(date|time|datetime|julianday|unixepoch)\(\s*\)|\bstrftime\(\s*:\d+:\s*\)", code)))


def _names_day(q, day):
    """Is this day itself in the question: "1 November", "Nov 1st", "1 to 15 November", "2026-11-01", "1/11"?"""
    year, month, d = day.split("-")
    name, n, m = _MONTHS[int(month) - 1] + r"[a-z]*", rf"0?{int(d)}(?:st|nd|rd|th)?", int(month)
    return bool(re.search(rf"(?<!\d){n}(\s*(to|and|until|till|-)\s*(the\s+)?\d+[a-z]*)?(\s+of)?\s+{name}\b|\b{name}\.?\s+(the\s+)?{n}(?!\w)"
                          rf"|(?<!\d){day}|(?<![\d./-])(0?{int(d)}[./-]0?{m}|0?{m}[./-]0?{int(d)})(?!\d)", q))


_DAY = r"(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?"
_DAY_MONTH, _MONTH_DAY = rf"{_DAY}(?:\s+of)?\s+{_MONTH.pattern}\b\.?", rf"{_MONTH.pattern}\b\.?\s+{_DAY}"
_FULL_DAY = rf"(?:\d{{4}}-\d\d-\d\d|(?:{_DAY_MONTH}|{_MONTH_DAY})(?:,?\s+\d{{4}})?)"
_TO = r"\s*(?:to|until|till|through|-|–|(?P<and{}>and))\s*"
_DAY_RANGE = re.compile(rf"(?<![\w./-])(?P<on>on\s+)?(?:(?P<a1>{_FULL_DAY}){_TO.format(1)}(?P<b1>{_FULL_DAY})"
                        rf"|(?P<a2>{_DAY}){_TO.format(2)}(?P<b2>{_DAY_MONTH})|(?P<a3>{_MONTH_DAY}){_TO.format(3)}(?P<b3>{_DAY}))(?!\w)")


def names_day_range(question):
    """Does the question name a range of days: "1 to 15 October", "2026-10-01 to 2026-10-15"? Not months, and not
    "on the 1st and 5th": those are two days."""
    return any(not (m["on"] and (m["and1"] or m["and2"] or m["and3"])) for m in _DAY_RANGE.finditer(question.lower()))


# ---------- A range of days: code reads it and writes the filter (LL-41) ----------

_WAS_FINISHED = re.compile(r"\b(resolved|solved|closed|finished|completed|done|fixed|resolutions|closures)\b|(?<!to )\b(resolve|solve|close|finish|complete|fix)\b(?! to\b)")
_WAS_CREATED = re.compile(r"\b(created?|raised?|logged|opened|submitted|reported|registered|arrived|received|new|(came|come|coming) in)\b")
_DID_OPEN = re.compile(r"\bdid( \w+){1,3} open\b")
# Not a word for created or resolved that code is sure of, or an event with a date that is not in the data
_OTHER_EVENT = re.compile(r"\b(responded|replied|answered|acknowledged|handled|cleared|ended|concluded|wrapped up|sorted out|dealt with"
                          r"|escalated|reopened|updated|cancell?ed|due)\b")
_THEN = r"from|between|during|in|on|for|the|any|of|days?|dates?|period"
_LINK = rf"(?:(?:{_THEN}|those|ones?|created|raised|opened|logged|yet|been|resolved|solved|closed|finished|completed|done|fixed|tickets?)\s+)*$"
# Just before the range: not these days
_NOT_THESE = re.compile(rf"(?:{_NOT}|\b(?:except|excluding|exclude|besides|other than|without|outside|before|after|since|until|till|by|up to))\s+{_LINK}")
# Or open during these days, which is not the same as created then
_OPEN_THEN = re.compile(rf"\b(?:open|active|outstanding|pending|ongoing|in progress|waiting|vendor)\s+(?:(?:{_THEN})\s+)*$")
_A_SCORE = re.compile(r"\b(csat|scores?|ratings?|prio|priority)\s+(of\s+)?$")  # "csat 1 to 3 October"
_MORE_DAYS = r"(?:,|and|or|&|to|-|until|till)\s*(?:the\s+)?"
_WEEKDAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?"
_OTHER_DATE = re.compile(
    rf"\d\w*\s*{_MORE_DAYS}#|#\s*{_MORE_DAYS}\d|#\s*,?\s*'?\d|\b(19|20)\d\d\b|\d/\d|\b\d{{1,2}}(:\d\d|\s*[ap]\.?m\b)|\b{_WEEKDAY}\b"
    r"|\b(yesterday|today|tonight|weekends?|weekdays?|working|business|quarters?|q[1-4]|mornings?|afternoons?|evenings?|nights?|noon|midnight)\b"
    r"|\b(last|past|previous|prior|this|next|first|second|same|other)\s+(\d+\s+)?(days?|weeks?|months?|years?|periods?)\b|\b(week|day) \d|\b(each|every) year\b"
    r"|\b\d{1,2}(st|nd|rd|th)\b|\bo['\u2019]?clock\b"
    r"|\b(ago|older|newer|earlier|later|vs|versus|compared?|excluded)\b")


def asked_days(question):
    """(column, first, last) of the one range of days in the question. A day is (year or None, month, day).
    Raises NotAnswered in any doubt: a wrong guess is a believable wrong number."""
    q = " ".join(question.lower().split())
    found = list(_DAY_RANGE.finditer(q))
    if len(found) != 1:
        raise NotAnswered(UNCLEAR_DAYS)
    m = found[0]
    before, after = q[:m.start()], q[m.end():]
    if (m["and1"] or m["and2"] or m["and3"]) and not re.search(r"\bbetween\s+$", before):  # "1 October and 5 October": two days?
        raise NotAnswered(UNCLEAR_DAYS)
    year = re.match(r",?\s+(?:(?:of|in)\s+)?((?:19|20)\d\d)(?![\w-])", after)
    rest = f"{before}#{after[year.end():] if year else after}"
    if _NOT_THESE.search(before) or _A_SCORE.search(before) or _OPEN_THEN.search(_DID_OPEN.sub("#", before)) or _OTHER_DATE.search(rest) or _MONTH_NAMED.search(rest):
        raise NotAnswered(UNCLEAR_DAYS)
    words = _NOT_FINISHED.sub(" ", rest)
    finished, created = bool(_WAS_FINISHED.search(words)), bool(_WAS_CREATED.search(words) or _DID_OPEN.search(words))
    if finished and created or _OTHER_EVENT.search(words):
        raise NotAnswered(WHICH_DATE)

    def read(text):
        if iso := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", text):
            return [int(n) for n in iso.groups()]
        name, y = _MONTH.search(text), re.search(r"\d{4}", text)
        return [int(y[0]) if y else None, _MONTHS.index(name[0][:3]) + 1 if name else None, int(re.search(r"(?<!\d)\d{1,2}(?!\d)", text)[0])]

    first, last = read(m["a1"] or m["a2"] or m["a3"]), read(m["b1"] or m["b2"] or m["b3"])
    if year:
        last[0] = last[0] or int(year[1])
    for i in (0, 1):  # "1 to 15 October 2026": the year and the month are said once
        first[i], last[i] = last[i] if first[i] is None else first[i], first[i] if last[i] is None else last[i]
    return "resolved_at" if finished else "created_at", tuple(first), tuple(last)


def limit_to_days(sql, column, first, last, stored):
    """The SQL with this range as its only date filter; everything else stays. None if that is not certain.
    stored: the column names of the table."""
    query = take_apart(sql)
    if query is None:
        return None
    outside = _JULIANDAY.sub(" ", plain_sql(f"{query.before} {query.after}")[0])  # a length of time is no date
    other = DATE_COLUMNS - {column}
    if columns_in(outside) & DATE_COLUMNS and re.search(r"[<>=]|\b(case|iif|filter|between|in|like|glob)\b", outside):
        return None
    if columns_in(outside if "group by" in outside else _JULIANDAY.sub(" ", plain_sql(query.after)[0])) & other:
        return None  # grouped or sorted by another date than the one that was asked for
    renamed, keep = set(re.findall(r"\bas (\w+)", outside)) - stored, []
    for part in query.parts:
        code, values = plain_sql(part)
        if columns_in(part) & DATE_COLUMNS and all(map(is_date_filter, re.split(r"\bor\b", part, flags=re.I))):
            if "first_response_at" in columns_in(part):  # the day of the first reply was meant: code can't tell that from the question
                return None
            of_day = r"\btime\(|\bsubstr(ing)?\((?!\s*\w+\s*,\s*[169]\s*[,)])"  # a time of day; 1, 6 and 9 are where year, month and day start
            if columns_in(part) & (stored - DATE_COLUMNS) or re.search(of_day, code) or any(re.search(r"%(?![YmdF])[A-Za-z]", v) for v in values):
                return None
            continue
        ended = re.fullmatch(r"\(*(\w+) is (not )?null\)*", code)
        if (columns_in(_JULIANDAY.sub(" ", code)) & DATE_COLUMNS and not (ended and (ended[2] or ended[1] != column))
                or columns_in(part) & renamed or any(re.search(r"\d{4}-\d\d", v) for v in values)):
            return None
        keep.append(f"({part})" if len(query.parts) == 1 and re.search(r"\bor\b", code) else part)
    keep.append(f"DATE({column}) BETWEEN '{first}' AND '{last}'")
    return f"{query.before} WHERE {' AND '.join(keep)} {query.after}".strip()


_PLAIN_DATE = r"['\"](\d{4}-(?:0[1-9]|1[0-2])-\d\d)(?:[ T]00:00(?::00(?:\.0+)?)?)?['\"]"
_ONE_DATE = rf"(?:{_PLAIN_DATE}|date(?:time)?\(\s*{_PLAIN_DATE}\s*\))"
_DATE_COMPARED = re.compile(
    rf"(?<![\w.])((?:\w+\.)?(?:{'|'.join(sorted(DATE_COLUMNS))}))\s*"
    rf"(?:(not\s+)?between\s+('[^']*'|\"[^\"]*\"|date(?:time)?\(\s*'[^']*'\s*\))\s+and\s+{_ONE_DATE}|(<=|==?|>(?!=))\s*{_ONE_DATE})", re.I)


def fix_dates(question, sql):
    """Whole days: '2026-10-31' is 00:00 on that day, so "<= '2026-10-31'" loses the 31st. Only <=, = , > and the end of
    BETWEEN are wrong with a plain date; >=, < and dates with another time stay as they are.
    The first of a month that the question does not name is the edge of a whole month, not a day that was asked for.
    shortcut: not IN, not the date written first, not DATE('x', '+1 month'); add them when the AI writes them."""
    q = " ".join(question.lower().split())

    def fix(m):
        try:
            date.fromisoformat(m[4] or m[5] or m[7] or m[8])
        except ValueError:  # 31 November
            return m[0]
        column, no, start, sign = m[1], m[2], m[3], m[6]
        day = m[4] or m[5] or m[7] or m[8]
        named = _names_day(q, day)
        edge = day.endswith("-01") and not named
        if sign and sign.startswith("="):
            return f"DATE({column}) = '{day}'"
        if sign == ">":  # "after 5 October" and "in October" written as > 30 September; not "from 5 October" or "the last 3 days"
            month_end = (date.fromisoformat(day) + timedelta(days=1)).day == 1
            leave_out = not edge and (re.search(r"\b(after|later than)\b", q) or month_end and not named)
            return f"DATE({column}) > '{day}'" if leave_out else f"{column} >= '{day}'"
        out = edge or named and not start and re.search(r"\b(before|earlier than|prior to)\b", q)
        end = f"{column} < '{day}'" if out else f"DATE({column}) <= '{day}'"
        return f"{'NOT ' if no else ''}({column} >= {start} AND {end})" if start else end

    return _DATE_COMPARED.sub(fix, sql)


_CASE = re.compile(r"\bcase when (.+?) then 1(?:\.0)?(?: else (?:0(?:\.0)?|null))? end\b", re.I)
_ALL_TICKETS = re.compile(r"\(\s*select\s+count\(\s*\*\s*\)\s+from\s+tickets\s*\)", re.I)


def status_filters(sql):
    """The conditions on status, as a list, or None if code can't tell which tickets the SQL counts.
    In WHERE, or for a percentage in CASE WHEN. In both, a percentage is always 100."""
    query = take_apart(_ALL_TICKETS.sub("1", sql))
    if query is None:
        return None
    where = [p for p in query.parts if "status" in columns_in(p)]
    if _ALL_TICKETS.search(sql):  # a share of all tickets: right only if status is the one filter and there are no groups
        return where if where == query.parts and "group by" not in query.after and not _CASE.search(query.before) else None
    cases = [c for c in _CASE.findall(query.before + " " + query.after) if "status" in columns_in(c)]
    rest = _CASE.sub("", query.before + " " + query.after)
    if any(c.column == "status" for c in compared_values(rest)):  # another way to count, such as SUM(status = 'Closed')
        return None
    if cases:
        return None if where else cases
    if re.search(r"\b100\b", query.before) and not _CASE.search(query.before):  # a share needs a total that is not filtered
        return None
    return where


def all_conditions(query):
    """The conditions of a Query in WHERE and in CASE WHEN, one by one."""
    cases = [take_apart(f"SELECT 1 FROM tickets WHERE {c}") for c in _CASE.findall(query.before + " " + query.after)]
    return query.parts + [p for c in cases if c for p in c.parts]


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


_HAPPY, _UNHAPPY = r"(?:happy|satisfied|pleased|content)", r"(?:unhappy|dissatisfied|unsatisfied|displeased)"
_HAPPIEST = re.compile(rf"\bhappiest\b|\bmost {_HAPPY}\b|\bleast {_UNHAPPY}\b")
_UNHAPPIEST = re.compile(rf"\bunhappiest\b|\bleast {_HAPPY}\b|\bmost {_UNHAPPY}\b")
_MOST_HAPPY_PEOPLE = re.compile(rf"\bmost (?:{_HAPPY}|{_UNHAPPY}) (?:customers|clients|users|people)\b")
_SCORE_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}


def happiest_order(question):
    """"desc" for the happiest, "asc" for the unhappiest, "" for both in one question, None if it asks for neither."""
    q = question.lower()
    high, low = bool(_HAPPIEST.search(q)), bool(_UNHAPPIEST.search(q))
    if _COUNT_OR_SHARE.search(q) or not (high or low):
        return None
    return "" if high and low else "desc" if high else "asc"


def may_mean_a_count(question):
    """"The most satisfied customers": the highest average, or the largest number of them."""
    return bool(_MOST_HAPPY_PEOPLE.search(question.lower()))


def ranks_by_csat(question, sql):
    """Does the SQL rank by plain average CSAT, over all scores, with the group that was asked for on top?"""
    query, wanted = take_apart(sql), happiest_order(question)
    if query is None or not wanted or not has_plain_csat(sql) or "group by" not in query.after:
        return False
    if any("csat_score_1_5" in p and not p.endswith("is not null") for p in query.parts):
        return False
    order = re.search(r"\border by (.+?)( asc| desc)?(?= limit |$|,)", query.after)
    names = re.findall(r"\bcsat_score_1_5\s*\)(?:\s*,\s*\d+\s*\))?\s*(?:as\s+)?(\w+)", query.before)
    return bool(order) and (order[1] in names or "csat_score_1_5" in order[1]) and (order[2] or " asc").strip() == wanted


def ranks_by_made_up_score(question, sql):
    """Does the SQL rank groups by tickets with a CSAT score that is not in the question? "The angriest client" does not
    say which scores count, or if few or many should be on top. This looks at the SQL, so it needs no list of such words."""
    query, q = take_apart(sql), question.lower()
    if query is None or _COUNT_OR_SHARE.search(q) or not ("group by" in query.after and "order by" in query.after):
        return False
    said = set(re.findall(r"\d+", q)) | {n for w, n in _SCORE_WORDS.items() if re.search(rf"\b{w}\b", q)}
    used = {n for p in query.parts if "csat_score_1_5" in p for n in re.findall(r"\d+", p.replace("csat_score_1_5", ""))}
    return not used <= said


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
