"""Answer quality checks: does a written AI answer stay true to the data it was given?

Pure code, no LLM. check_answer(answer, prompt) lists every problem; an empty list = pass.
The source is the prompt the LLM was really sent:
  ticket IDs and team names must be in its <data> block,
  numbers must be somewhere in the prompt (the data, or the prompt's own wording, e.g. "top 5").
Used by quality_eval.py. Not shown in the dashboard.
"""
import re

from config import KNOWN_VALUES
from rag_common import TICKET_ID_RE

TEAMS = KNOWN_VALUES["assigned_team"]  # hand-written list, never read from the database
DATA_RE = re.compile(r"<data>(.*?)</data>", re.S)
NUMBER_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
PRIORITY_RE = re.compile(r"\bP[1-4]\b")
LIST_NUMBER_RE = re.compile(r"^\s*\d+[.)]\s", re.M)
# Capitalised words ending in "Team", e.g. "Network Team".
# shortcut: a made-up name without "Team" ("Network Ops") is not caught; add a pattern if marks show it.
TEAM_PHRASE_RE = re.compile(r"\b(?:[A-Z][\w&-]*\s)+Team\b")


def data_block(prompt):
    return "\n".join(DATA_RE.findall(prompt or ""))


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


def check_answer(answer, prompt):
    answer, data = answer or "", data_block(prompt)
    problems = []

    bad_ids = sorted({i for i in TICKET_ID_RE.findall(answer) if i not in data})
    if bad_ids:
        problems.append(f"ticket IDs not in the data: {', '.join(bad_ids)}")

    low_answer, low_data = answer.lower(), data.lower()
    bad_teams = [t for t in TEAMS if t.lower() in low_answer and t.lower() not in low_data]
    unknown = sorted({p for p in TEAM_PHRASE_RE.findall(answer) if not any(p.endswith(t) for t in TEAMS)})
    if bad_teams or unknown:
        problems.append(f"teams not in the data: {', '.join(bad_teams + unknown)}")

    allowed = _allowed_numbers(prompt)
    bad_numbers = [n for n in _numbers(answer) if n not in allowed]
    if bad_numbers:
        shown = sorted({f"{n:g}" for n in bad_numbers})
        problems.append(f"numbers not in the data: {', '.join(shown)}")
    return problems
