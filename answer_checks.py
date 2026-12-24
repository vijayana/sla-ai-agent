"""Answer quality checks: does a written AI answer stay true to the data it was given?

Pure code, no LLM. check_answer(answer, prompt) lists every problem; an empty list = pass.
The source is the prompt the LLM was really sent:
  ticket IDs and team names must be in its <data> block,
  numbers must be somewhere in the prompt (the data, or the prompt's own wording, e.g. "top 5").
  a count written next to a team or priority ("Cloud Ops had 12 breaches") must be that one's own count.
  So must counts given to a list: "A, B and C, with 6 breaches each" and "with 6, 6 and 4 respectively".
  "this week" is flagged when the data's Period line is not the last 7 days.
Limit: other ways to write a count, and wrong statements without numbers ("priorities range from P2 to
P4" when one ticket is P1), still pass. Your marks catch those.
Used by quality_eval.py. check_action is stricter and decides which Weekly Brief actions the dashboard shows.
"""
import re

from config import KNOWN_VALUES
from rag_common import TICKET_ID_RE

TEAMS = KNOWN_VALUES["assigned_team"]  # hand-written list, never read from the database
DATA_RE = re.compile(r"<data>(.*?)</data>", re.S)
NUMBER_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
PRIORITY_RE = re.compile(r"\bP[1-4]\b")
LIST_NUMBER_RE = re.compile(r"^\s*\d+[.)]\s", re.M)
# Capitalised words before "Team" or "team", e.g. "Network Team", "the Cloud Ops team"; on one line.
# At most 7 words, so a long run of capitalised words cannot make the search slow.
# shortcut: a made-up name without "Team" ("Network Ops") is not caught; add a pattern if marks show it.
TEAM_PHRASE_RE = re.compile(r"\b(?:the[ \t]+)?[A-Z][\w&-]*[ \t]+(?:(?:[A-Z][\w&-]*|\d+)[ \t]+){0,6}[Tt]eam\b")
TEAM_NAMES = [t.removesuffix(" Team").split() for t in TEAMS]
CATEGORY_WORDS = {w for c in KNOWN_VALUES["category"] for w in c.split()}
SENTENCE_START_RE = re.compile(r"(?:^|[\n.!?:;)])[\s*_\"(-]*$")
# Counts in the data: {'Cloud Ops': 8, 'P3 - Medium': 29}
COUNT_RE = re.compile(r"'([^']+)':\s*(\d+)")
# Between a name and its count, on one line: "Cloud Ops: 8", "Cloud Ops (8", "Cloud Ops had 8"
COUNT_GAP = r"[ \t*:(\u2013\u2014-]*(?:\b(?:had|has|have|with|saw|recorded)[ \t]+)?"
# (?!...): in "Cloud Ops and DBA Operations with 6, 6, and 4" the first 6 is not DBA Operations' count
COUNT_END = r"(?!\d)(?!,?\s*(?:and\s+)?\d)(?=\s*(?:breach|ticket|incident|[),;*]|\.(?!\d)|$))"
# "with 6 breaches each", "each with 6 breaches", "each having 6"
EACH_RE = re.compile(r"\b(\d+)\s+(?:\w+\s+)?each\b|\beach\s+(?:with|having|had|has)\s+(\d+)\b", re.I)
# "with 6, 6, and 4 breaches respectively"
RESPECTIVELY_RE = re.compile(r"((?:\d+\s*,\s*)*\d+\s*,?\s*and\s+\d+)\s*(?:\w+\s+)?respectively\b", re.I)
PERIOD_RE = re.compile(r"^Period: (.*)$", re.M)
WEEK_RE = re.compile(r"\b(?:this|past|last) week\b", re.I)


def data_block(prompt):
    # prompts.DATA_RULE says "between <data> and </data>": that "and" is not a data block
    return "\n".join(d for d in DATA_RE.findall(prompt or "") if d.strip() != "and")


def _numbers(text):
    text = TICKET_ID_RE.sub(" ", text)
    text = PRIORITY_RE.sub(" ", text)
    text = LIST_NUMBER_RE.sub(" ", text)
    return [float(n.replace(",", "")) for n in NUMBER_RE.findall(text)]


def _allowed_numbers(prompt):
    """Every number in the prompt, plus each rounded to 0 and 1 decimals ("57%" for 57.3)."""
    allowed = set()
    for n in _numbers(prompt):
        allowed |= {n, round(n), round(n, 1)}
    return allowed


def _wrong_counts(answer, data):
    """Counts given to the wrong team or priority: ["Cloud Ops 12 (data says 8)"]."""
    counts = {}
    for name, n in COUNT_RE.findall(data):
        counts[name] = int(n)
        if PRIORITY_RE.match(name):
            counts[name[:2]] = int(n)  # "P3 - Medium" is often written as P3
    wrong = set()
    if counts:
        names = re.compile("|".join(re.escape(n) for n in sorted(counts, key=len, reverse=True)), re.I)
        by_lower = {n.lower(): n for n in counts}
        for sentence in re.split(r"\n|(?<=[.;])\s", answer):
            each, listed = EACH_RE.search(sentence), RESPECTIVELY_RE.search(sentence)
            if each or listed:
                before = sentence[:(each or listed).start()]
                found = [by_lower[n.lower()] for n in names.findall(before)]
                given = [int(n) for n in re.findall(r"\d+", listed.group(1))] if listed else \
                    [int(each.group(1) or each.group(2))] * len(found)
                if len(found) == len(given):
                    wrong |= {f"{n} {g} (data says {counts[n]})" for n, g in zip(found, given) if g != counts[n]}
    for name, right in counts.items():
        pattern = rf"\b{re.escape(name)}\b(?:[ \t]+Team\b)?{COUNT_GAP}(\d+(?:,\d{{3}})*){COUNT_END}"
        for found in re.findall(pattern, answer, re.I | re.M):
            if int(found.replace(",", "")) != right:
                wrong.add(f"{name} {found} (data says {right})")
    return sorted(wrong)


def _unknown_teams(answer):
    """Made-up "... Team" names. "The Team" is no name, and "Cloud Ops Team" is Cloud Ops with a word added.
    A real name with more in front is made up ("Cloud Infrastructure Team"), unless it is one word that starts
    the sentence ("Coach Infrastructure Team").
    shortcut: "Global Infrastructure Team" at the start of a sentence passes, because Global could be a verb
    like Coach; only category words (Cloud) are ruled out. Use a list of verbs if marks show one."""
    unknown = set()
    answer = re.sub(r"[*`]", "", answer)  # "the **Cloud Infrastructure** team" is one name
    for match in TEAM_PHRASE_RE.finditer(answer):
        name = re.sub(r"^[Tt]he\s+", "", match[0])
        has_the = name != match[0]
        words = [w for w in name.split() if w not in ("Team", "team")]
        real = next((t for t in TEAM_NAMES if words[-len(t):] == t), None)
        if real:
            extra = words[:-len(real)]
            starts_sentence = (len(extra) == 1 and not has_the and extra[0] not in CATEGORY_WORDS
                               and SENTENCE_START_RE.search(answer[:match.start()]))
            made_up = extra and not starts_sentence
        else:  # "Ask team leads" is no name
            made_up = words and (has_the or name.endswith("Team"))
        if made_up:
            unknown.add(name)
    return sorted(unknown)


def check_answer(answer, prompt):
    answer, data = answer or "", data_block(prompt)
    problems = []

    bad_ids = sorted({i for i in TICKET_ID_RE.findall(answer) if i not in data})
    if bad_ids:
        problems.append(f"ticket IDs not in the data: {', '.join(bad_ids)}")

    low_answer, low_data = answer.lower(), data.lower()
    bad_teams = [t for t in TEAMS if t.lower() in low_answer and t.lower() not in low_data]
    unknown = _unknown_teams(answer)
    if bad_teams or unknown:
        problems.append(f"teams not in the data: {', '.join(bad_teams + unknown)}")

    allowed = _allowed_numbers(prompt)
    bad_numbers = [n for n in _numbers(answer) if n not in allowed]
    if bad_numbers:
        shown = sorted({f"{n:g}" for n in bad_numbers})
        problems.append(f"numbers not in the data: {', '.join(shown)}")

    period = PERIOD_RE.search(data)
    if period and "Last 7 days" not in period.group(1) and WEEK_RE.search(answer):
        problems.append(f"says week, but the period is: {period.group(1)}")

    wrong_counts = _wrong_counts(answer, data)
    if wrong_counts:
        problems.append(f"count given to the wrong name: {', '.join(wrong_counts)}")
    return problems


# shortcut: a deadline or target worded another way still passes; add a pattern when marks show one.
NUMBER_WORD = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|"
               r"half|a\s+third|a\s+quarter|a\s+dozen|double)")
DEADLINE_RE = re.compile(
    r"\b(?:by|before|until)\s+(?:the\s+)?(?:end|next|this|tomorrow|today|eod|eow|q[1-4]|monday|tuesday|"
    r"wednesday|thursday|friday|saturday|sunday|january|february|march|april|may|june|july|august|"
    r"september|october|november|december)\b"
    r"|\bwithin\s+(?:a|an|one|two|three|four|the\s+next|\w+)\s+(?:hours?|days?|weeks?|months?|quarters?)\b"
    r"|\b(?:next|this|coming)\s+(?:week|month|quarter|sprint)\b|\bper\s+(?:day|week|month)\b"
    r"|\b(?:target|goal|aim)\s+(?:of|to|is)\b|\bdeadline\b|\bpercent\b|%"
    # "by two tickets" is a target, "by reviewing them" is how to do it
    r"|\b(?:reduc|cut|lower|rais|increas|improv|decreas)\w*\b[^.]*\bby\s+(?:\d|" + NUMBER_WORD + r"\b)",
    re.I)
WORD_COUNT_RE = re.compile(r"\b(?!one\b)" + NUMBER_WORD + r"\s+(?:\w+\s+)?(?:breach|ticket|incident)", re.I)
# "a top priority" and "the most common issues" do not call a team the worst
SUPERLATIVE_RE = re.compile(r"\b(?:(?:most|highest|top)\b(?!\s+(?:priorit|common|critical|urgent|frequent|important))|"
                            r"worst|biggest|largest|greatest)\b|\bmore\s+\w+\s+than\s+any\b", re.I)


def check_action(action, prompt, top_teams):
    """One Weekly Brief action, stricter than check_answer: no numbers at all, at least one team that is
    in the data, no target or deadline, and "most"/"worst" only next to a team tied for the most breaches.
    top_teams: the teams tied for the most breaches. An empty list = pass."""
    problems = check_answer(action, prompt)
    data, low = data_block(prompt).lower(), (action or "").lower()
    named = [t for t in TEAMS if t.lower() in low and t.lower() in data]
    rest = PRIORITY_RE.sub(" ", re.sub("|".join(re.escape(t) for t in TEAMS), " ", action or "", flags=re.I))
    if re.search(r"\d", rest) or WORD_COUNT_RE.search(rest):
        problems.append("has a number; the summary gives the numbers")
    if not named:
        problems.append("names no team from the data")
    deadline = DEADLINE_RE.search(action or "")
    if deadline:
        problems.append(f"target or deadline: {deadline.group(0)}")
    if SUPERLATIVE_RE.search(action or ""):
        wrong = [t for t in named if t not in top_teams]
        if wrong:
            problems.append(f"calls {', '.join(wrong)} the worst; most breaches: {', '.join(top_teams) or 'none'}")
    return problems
