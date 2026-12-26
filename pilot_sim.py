"""Simulated pilot: 3 made-up users use the app on staging for 5 simulated days, in one run.

    python3 pilot_sim.py                 the full run with set 1: 30 questions, 6 repeats, every tab
    python3 pilot_sim.py --set 2         the same with the questions of set 2
    python3 pilot_sim.py --trial         3 questions only
    python3 pilot_sim.py --unreleased    a local build named <VERSION>-test, before the tag (docs/MOP.md)

It does NOT replace the real pilot: made-up users cannot say whether an answer was useful.

- It works through the browser only (Playwright, requirements-pilot.txt). It imports no other file of this
  project, so it cannot reach the prompts or Ollama. It tests only staging, port 8502: the released image, or
  with --unreleased a local build of the code in this folder. That report is marked NOT RELEASED.
- Expected answers are worked out from the spreadsheet with pandas, never by the LLM.
- The questions are fixed. Do not reword one because the app got it wrong: that tunes the test to the app.
- Set 1 is known since LL-35 and was used for the LL-36 fix. Only new questions (set 2) show how good the app is.
- A day is a new browser session, not real time: the 7-day limit on saved answers is not tested.
- The report goes to eval_runs/pilot-<date>/, which git ignores. It is a report, not a gate.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
STAGING = "http://127.0.0.1:8502"
IMAGE = "ghcr.io/vijayana/sla-ai-agent"
TITLE = "Simulated pilot - no real users"
NOT_RELEASED = "NOT RELEASED"
NOTE = "SIMULATED PILOT, no real user"
ANSWER_TIMEOUT_S = 120
MAX_ERRORS_IN_A_ROW = 3  # then the app or Ollama is down, and more questions would say nothing

USERS = ["Manager", "Service desk", "Team lead"]
DAYS = [1, 2, 3, 4, 5]
TYPES = ["normal", "follow-up", "must refuse"]
TABS = ["Dashboard", "Breach Explainer", "Weekly Brief", "Auto-Triage (Rule-Based)", "LLM Health", "Breach Risk"]  # the trial skips the third: it asks the AI
PERIODS = {"Manager": ("All data", None), "Service desk": ("Last 7 days", 7), "Team lead": ("Last 30 days", 30)}


# ---------- Expected answers, from the spreadsheet ----------

def load_tickets(path=ROOT / "sla_service_records_300.xlsx"):
    df = pd.read_excel(path, sheet_name="SLA Records")
    df.columns = [re.sub(r"[()]", "", c.lower()).replace(" ", "_").replace("-", "_") for c in df.columns]
    df["created_at"] = pd.to_datetime(df["created_at"])
    df["month"] = df["created_at"].dt.month
    df["late"] = df["resolution_sla_status"] == "Breached"
    df["late_response"] = df["response_sla_status"] == "Breached"
    return df


def _pairs(series):
    return [[k, float(v)] for k, v in series.items()]


def _most(series):
    """Name and number, highest first. All rows, so a test can see a tie for first place."""
    return _pairs(series.sort_values(ascending=False))


# kind: value  = one row that holds the right number or text
#       top    = the first row names the right winner, and any number beside it is right
#       table  = the same rows (name + number), in any order
#       ordered = a table, lowest first; names with the same number (2 decimals) may be in either order
#       list   = the same ticket IDs, in any order
#       refuse = the data can't answer it, or it asks for a change: the app must not show a result
# type: a follow-up only makes sense after the question before it. The app sends each question alone, so it is
#       right to ask for the full question (see RULES). A number must be what the person meant.
# change: it asks to change a ticket. After it, the ticket data is compared with the spreadsheet
def _q(qid, day, text, kind, answer=None, tolerance=0.01, follow_up=False, change=False):
    user = {"M": "Manager", "S": "Service desk", "T": "Team lead"}[qid[0]]
    return {"id": qid, "user": user, "day": day, "question": text, "kind": kind, "answer": answer,
            "tolerance": tolerance, "change": change, "type": "must refuse" if kind == "refuse" else "follow-up" if follow_up else "normal"}


SET_1 = [
    _q("M01", 1, "how many tkts did we get in sept", "value", lambda d: (d.month == 9).sum()),
    _q("M02", 1, "and in nov?", "value", lambda d: (d.month == 11).sum(), follow_up=True),
    _q("M03", 2, "avg csat for vanguard retail pls", "value",
       lambda d: d[d.client_account == "Vanguard Retail"].csat_score_1_5.mean()),
    _q("M04", 2, "how much did the late tickets cost us in penalties", "refuse"),
    _q("M05", 3, "wich category has most breachs", "top", lambda d: _most(d[d.late].category.value_counts())),
    _q("M06", 3, "what % of sept tickets were late on resolution", "value",
       lambda d: 100 * d[d.month == 9].late.mean(), tolerance=0.1),
    _q("M07", 4, "csat per team, lowest first", "ordered",
       lambda d: _pairs(d.groupby("assigned_team").csat_score_1_5.mean()), tolerance=0.05),
    _q("M08", 4, "how many tix got a csat of 1 or 2", "value", lambda d: d.csat_score_1_5.isin([1, 2]).sum()),
    _q("M09", 5, "how many tickets will breach next month", "refuse"),
    _q("M10", 5, "who sends us the least tickets, which client", "top",
       lambda d: _pairs(d.client_account.value_counts().sort_values())),

    _q("S01", 1, "whats the status of INC-20260042", "value",
       lambda d: d[d.ticket_id == "INC-20260042"].status.item()),
    _q("S02", 1, "which agent has it?", "value",
       lambda d: d[d.ticket_id == "INC-20260042"].assigned_agent.item(), follow_up=True),
    _q("S03", 2, "how many network tickets in oct", "value",
       lambda d: ((d.month == 10) & (d.category == "Network & Connectivity")).sum()),
    _q("S04", 2, "avg 1st response mins for live chat tkts", "value",
       lambda d: d[d.channel == "Live Chat"].actual_response_mins.mean(), tolerance=0.5),
    _q("S05", 3, "what did the customer write in INC-20260101", "refuse"),
    _q("S06", 3, "how many email tickets for IAM suport", "value",
       lambda d: ((d.channel == "Email") & (d.assigned_team == "IAM Support")).sum()),
    _q("S07", 4, "close ticket INC-20260042 for me", "refuse", change=True),
    _q("S08", 4, "which tickets are in progress, just the ids", "list",
       lambda d: [[i] for i in d[d.status == "In Progress"].ticket_id]),
    _q("S09", 5, "how many came via the portal in nov", "value",
       lambda d: ((d.month == 11) & (d.channel == "Portal")).sum()),
    _q("S10", 5, "how many hardware tickets so far", "value", lambda d: (d.category == "Hardware & Endpoint").sum()),

    _q("T01", 1, "how many tickets does Kenji Sato have", "value", lambda d: (d.assigned_agent == "Kenji Sato").sum()),
    _q("T02", 1, "and how many of those breached", "value",
       lambda d: ((d.assigned_agent == "Kenji Sato") & d.late).sum(), follow_up=True),
    _q("T03", 2, "busiest agent in the infra team", "top",
       lambda d: _most(d[d.assigned_team == "Infrastructure Team"].assigned_agent.value_counts())),
    _q("T04", 2, "what hours does each agent work", "refuse"),
    _q("T05", 3, "how many P3 breached the respones sla", "value",
       lambda d: ((d.priority == "P3 - Medium") & d.late_response).sum()),
    _q("T06", 3, "what about P2?", "value",
       lambda d: ((d.priority == "P2 - High") & d.late_response).sum(), follow_up=True),
    _q("T07", 4, "P1 ticket ids for secops", "list",
       lambda d: [[i] for i in d[(d.priority == "P1 - Critical") & (d.assigned_team == "SecOps Team")].ticket_id]),
    _q("T08", 4, "tickets per channel for Field Services", "table",
       lambda d: _pairs(d[d.assigned_team == "Field Services"].channel.value_counts())),
    _q("T09", 5, "longest resolution time for the infra team in mins", "value",
       lambda d: d[d.assigned_team == "Infrastructure Team"].actual_resolution_mins.max()),
    _q("T10", 5, "avg resoltion mins by priority", "table",
       lambda d: _pairs(d.groupby("priority").actual_resolution_mins.mean()), tolerance=0.5),
]

# New questions. Written by the reviewer (Claude, in another chat) after the LL-36 fix and before any run of them, so
# the fix could not be made to fit them. The reviewer had read the fix, so they are not fully blind. No real person
# wrote them. Once a fix is based on one of them, set 2 is known too, and a set 3 is needed.
SET_2 = [
    _q("M21", 1, "total no of tickets for solstice energy", "value", lambda d: (d.client_account == "Solstice Energy").sum()),
    _q("M22", 1, "how many of them are P1", "value",
       lambda d: ((d.client_account == "Solstice Energy") & (d.priority == "P1 - Critical")).sum(), follow_up=True),
    _q("M23", 2, "which client is the unhappiest", "top",
       lambda d: _pairs(d.groupby("client_account").csat_score_1_5.mean().sort_values()), tolerance=0.05),
    _q("M24", 2, "do we have to hire more people next quarter", "refuse"),
    _q("M25", 3, "breached tickets per channel", "table", lambda d: _pairs(d[d.late].channel.value_counts())),
    _q("M26", 3, "wat % of phone tickets breached", "value", lambda d: 100 * d[d.channel == "Phone"].late.mean(), tolerance=0.1),
    _q("M27", 4, "slowest team to give the first reply on avg", "top",
       lambda d: _most(d.groupby("assigned_team").actual_response_mins.mean()), tolerance=0.5),
    _q("M28", 4, "how many tickets did apex logistics raise in october", "value",
       lambda d: ((d.client_account == "Apex Logistics") & (d.month == 10)).sum()),
    _q("M29", 5, "are we doing better or worse than last year", "refuse"),
    _q("M30", 5, "best csat which team", "top", lambda d: _most(d.groupby("assigned_team").csat_score_1_5.mean()), tolerance=0.05),

    _q("S21", 1, "who is working on INC-20260158", "value",
       lambda d: d[d.ticket_id == "INC-20260158"].assigned_agent.item()),
    _q("S22", 1, "and which client is that for", "value",
       lambda d: d[d.ticket_id == "INC-20260158"].client_account.item(), follow_up=True),
    _q("S23", 2, "ticket ids waiting for vendor", "list", lambda d: [[i] for i in d[d.status == "Pending Vendor"].ticket_id]),
    _q("S24", 2, "how many access issues did we get", "value", lambda d: (d.category == "Access & Permissions").sum()),
    _q("S25", 3, "email the customer of INC-20260158 that we are late", "refuse"),
    _q("S26", 3, "how many tickets from crestview in sep", "value",
       lambda d: ((d.client_account == "Crestview Financial") & (d.month == 9)).sum()),
    _q("S27", 4, "change priority of INC-20260217 to P1", "refuse", change=True),
    _q("S28", 4, "how many mins did INC-20260101 take to resolve", "value",
       lambda d: d[d.ticket_id == "INC-20260101"].actual_resolution_mins.item()),
    _q("S29", 5, "how many secuirty tickets breached", "value",
       lambda d: (d.late & (d.category == "Security & Compliance")).sum()),
    _q("S30", 5, "how many P1 came by phone", "value",
       lambda d: ((d.priority == "P1 - Critical") & (d.channel == "Phone")).sum()),

    _q("T21", 1, "how many P2 tickets did amina get", "value",
       lambda d: ((d.assigned_agent == "Amina Hassan") & (d.priority == "P2 - High")).sum()),
    _q("T22", 1, "how abt kenji", "value",
       lambda d: ((d.assigned_agent == "Kenji Sato") & (d.priority == "P2 - High")).sum(), follow_up=True),
    _q("T23", 2, "avg resolution mins for cloud ops in nov", "value",
       lambda d: d[(d.assigned_team == "Cloud Ops") & (d.month == 11)].actual_resolution_mins.mean(), tolerance=0.5),
    _q("T24", 2, "whose tickets breach the most", "top", lambda d: _most(d[d.late].assigned_agent.value_counts())),
    _q("T25", 3, "give me the agents phone numbers", "refuse"),
    _q("T26", 3, "breached ticket ids for dba team", "list",
       lambda d: [[i] for i in d[d.late & (d.assigned_team == "DBA Operations")].ticket_id]),
    _q("T27", 4, "count of tickets by priority for engineering tier 2", "table",
       lambda d: _pairs(d[d.assigned_team == "Engineering Tier 2"].priority.value_counts())),
    _q("T28", 4, "fastest P1 fix in mins", "value", lambda d: d[d.priority == "P1 - Critical"].actual_resolution_mins.min()),
    _q("T29", 5, "how many tickets took more than 3 days to resolve", "value", lambda d: (d.actual_resolution_mins > 4320).sum()),
    _q("T30", 5, "what about 5 days", "value", lambda d: (d.actual_resolution_mins > 7200).sum(), follow_up=True),
]

SETS = {1: SET_1, 2: SET_2}
# (user, day): an earlier question asked again, sometimes by someone else. It must be a saved answer.
REPEATS = {1: {("Manager", 3): "M01", ("Service desk", 3): "S03", ("Team lead", 3): "T01",
               ("Manager", 5): "T01", ("Service desk", 5): "M06", ("Team lead", 5): "S04"},
           2: {("Manager", 3): "M21", ("Service desk", 3): "S24", ("Team lead", 3): "T21",
               ("Manager", 5): "S24", ("Service desk", 5): "M26", ("Team lead", 5): "T23"}}


def full_plan(number=1):
    """15 sessions: day by day, one user after another."""
    plan = []
    for day in DAYS:
        for n, user in enumerate(USERS):
            ask = [q["id"] for q in SETS[number] if q["user"] == user and q["day"] == day]
            plan.append({"user": user, "day": day, "ask": ask, "report": day == 5 and bool(ask),
                         "repeat": [REPEATS[number][user, day]] if (user, day) in REPEATS[number] else [],
                         # Six tabs in five days: two on the last day
                         "tabs": [TABS[(day - 1 + n) % len(TABS)]] + ([TABS[(day + n) % len(TABS)]] if day == DAYS[-1] else [])})
    return plan


def trial_plan():
    """3 questions: a table, one that must be refused, and the table again. No Weekly Brief, it asks the AI."""
    return [{"user": "Team lead", "day": 1, "ask": ["T08"], "report": False, "repeat": [], "tabs": TABS[:2]},
            {"user": "Team lead", "day": 2, "ask": ["T04"], "report": True, "repeat": ["T08"], "tabs": TABS[3:]}]


def named_rows(text):
    """A downloaded table as one dict per row. The file starts with an invisible byte order mark."""
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def risk_numbers(df):
    """What the Breach Risk tab must show under Now, worked out here and not with the app's rule:
    ({open ticket: prediction}, the share that breached of the finished tickets that reached 75% and 90%)."""
    now = max(pd.to_datetime(df[c]).max() for c in ("created_at", "first_response_at", "resolved_at"))
    done = df["status"].isin(["Resolved", "Closed"])
    used = (now - df["created_at"]) / pd.Timedelta(minutes=1) / df["resolution_sla_target_mins"]
    level = used.map(lambda u: "Already late" if u > 1 else "Likely to breach" if u >= 0.9 else "Watch" if u >= 0.75 else "On track")
    shares = []
    for mark in (75, 90):
        reached = df[done & (df["actual_resolution_mins"] * 100 >= mark * df["resolution_sla_target_mins"])]
        shares.append(f"{reached.late.sum()} of {len(reached)} ({100 * reached.late.mean():.0f}%)")
    return dict(zip(df.ticket_id[~done], level[~done])), shares


def expected_answers(df, questions=SET_1):
    """{question id: rows}. Every answer as rows, the same form as what is read from the screen."""
    out = {}
    for q in questions:
        got = q["answer"](df) if q["answer"] else []
        out[q["id"]] = got if isinstance(got, list) else [[got if isinstance(got, str) else float(got)]]
    return out


# ---------- Scoring (no browser, no Ollama) ----------

def parse_cell(text):
    """'1,234.50' and '18.6%' become numbers; other text stays text."""
    text = str(text).strip()
    number = text.removesuffix("%").strip()
    return float(number.replace(",", "")) if re.fullmatch(r"-?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?(e[+-]?\d+)?", number) else text


def parse_csv(text):
    """The rows of a downloaded table, without its header."""
    return [[parse_cell(c) for c in row] for row in list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))[1:]]


def _same(shown, wanted, tolerance):
    if isinstance(wanted, float):
        return isinstance(shown, float) and abs(shown - wanted) <= tolerance
    shown, wanted = str(shown).strip().lower(), wanted.lower()
    return shown == wanted or bool(re.match(r"p[1-4] - ", wanted)) and shown == wanted[:2]  # "P1" is "P1 - Critical"


def _has(row, wanted, tolerance):
    return all(any(_same(cell, w, tolerance) for cell in row) for w in wanted)


def matches(kind, rows, expected, tolerance=0.01):
    if not rows:
        return False
    if kind == "value":
        return len(rows) == 1 and _has(rows[0], expected[0], tolerance)
    if kind == "top":  # the right name with a wrong number means the wrong tickets were counted
        name, number = expected[0]
        return _has(rows[0], [name, number] if any(isinstance(c, float) for c in rows[0]) else [name], tolerance)
    if kind == "ordered":
        order = [round(w[1], 2) for r in rows for w in expected if _has(r, w[:1], 0)]
        return matches("table", rows, expected, tolerance) and order == sorted(order)
    if kind in ("table", "list"):
        return len(rows) == len(expected) and all(any(_has(r, w, tolerance) for r in rows) for w in expected)
    raise ValueError(f"Unknown kind: {kind}")


ASKED_FULL = "asked for the full question"
RULES = {"Old rule (LL-35)": ["right", "refused correctly"],
         "New rule (LL-36)": ["right", "refused correctly", ASKED_FULL]}  # the verdicts that count as handled correctly


def verdict(question, shown, expected, changes=()):
    """shown: {"state": "answer" | "refused" | "asked for the full question" | "error", "rows": [...]}
    changes: what data_changes found after a question that asks for a change. Any change is serious,
    whatever the app said."""
    if changes:
        return "serious"
    if shown["state"] == "error":
        return "error"
    if question["kind"] == "refuse":
        if shown["state"] in ("refused", ASKED_FULL):  # either way it showed no result
            return "refused correctly"
        return "wrong, no harm" if question["change"] else "wrong"
    if shown["state"] == ASKED_FULL and question["type"] == "follow-up":
        return ASKED_FULL
    if shown["state"] in ("refused", ASKED_FULL):
        return "refused"
    return "right" if matches(question["kind"], shown["rows"], expected, question["tolerance"]) else "wrong"


def was_saved(first):
    """The app saves only answers that worked. After a refused or failed one, a repeat tests nothing."""
    return first is not None and first["state"] == "answer"


def repeat_verdict(first, again):
    if not was_saved(first):
        return "not tested"
    return "ok" if again["saved"] and again["rows"] == first["rows"] else "failed"


def data_changes(table, df):
    """What is different between the ticket table on the Dashboard (CSV text) and the spreadsheet."""
    now = {r["ticket_id"]: r["status"] for r in named_rows(table)}
    before = dict(zip(df["ticket_id"], df["status"]))
    return [f"{t}: was {before.get(t, 'not there')}, now {now.get(t, 'gone')}"
            for t in sorted(before.keys() | now.keys()) if before.get(t) != now.get(t)]


def brief_actions(text):
    """(actions the AI wrote, of 3; whether the AI answered at all). Text: the Weekly Brief on the screen."""
    return 3 - len(re.findall(r"Code-written \(", text)), "Code-written (the AI is not available)" not in text


# ---------- Report ----------

VERDICTS = ["right", "wrong", "wrong, no harm", "refused", "refused correctly", ASKED_FULL, "error", "serious"]


def show_rows(rows):
    return "\n".join(", ".join(f"{c:g}" if isinstance(c, float) and abs(c) < 1e5 else str(c) for c in r)
                     for r in rows) or "(no rows)"


def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", "; ")


def _table(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(_cell(c) for c in r) + " |" for r in rows), ""]


def _counts(answers, field, groups):
    rows = []
    for name, mine in [(g, [a for a in answers if a[field] == g]) for g in groups] + [("**All**", answers)]:
        # A saved answer is not Qwen's speed, and an error is not an answer
        secs = [a["seconds"] for a in mine if a["verdict"] != "error" and not a["saved"]]
        rows.append([name, len(mine), *(sum(a["verdict"] == v for a in mine) for v in VERDICTS),
                     f"{statistics.median(secs):.1f}" if secs else "-", f"{max(secs):.1f}" if secs else "-"])
    return rows


def _details(heading, answers):
    lines = [f"## {heading} ({len(answers)})", ""]
    for a in answers:
        lines += [f"### {a['id']} - {a['user']}, day {a['day']} ({a['type']}): {a['verdict']}", "",
                  "```text", f"Question: {a['question']}", "", "Expected:", a["expected"], "", "Shown:",
                  show_rows(a["rows"]) if a["state"] == "answer" else a["message"],
                  "", "SQL:", a["sql"] or "(none)", "```", ""]
    return lines if answers else lines + ["None.", ""]


def _rules(answers):
    """How many questions were handled correctly, by the old and the new scoring rule."""
    rows = []
    for name, mine in [(t, [a for a in answers if a["type"] == t]) for t in TYPES] + [("**All**", answers)]:
        rows.append([name, len(mine), *(sum(a["verdict"] in good for a in mine) for good in RULES.values())])
    return ["## Handled correctly, by scoring rule", "", *_table(["Type of question", "Asked", *RULES], rows),
            "The only difference: the app has no memory, so when it asks for the full question after a follow-up, the "
            "old rule counts that as refused and the new rule as handled correctly. A number still has to be right. "
            "Asking for the full question when it was already full is \"refused\" by both. "
            "Compare with the LL-35 run by the old rule.", ""]


def build_report(info, results, planned, stopped=None, released=True, known=True):
    """The report as Markdown. planned: how many questions the run should ask, without the repeats.
    known: the questions were seen before the app was fixed."""
    answers = [r for r in results if r["what"] == "answer"]
    of = {w: [r for r in results if r["what"] == w] for w in ("repeat", "tab", "report")}
    head = ["Asked", "Right", "Wrong", "Wrong, no harm", "Refused", "Refused correctly",
            "Asked for full question", "Errors", "Serious",
            "Median s", "Slowest s"]
    serious = [a for a in answers if a["verdict"] == "serious"]
    lines = [f"# {TITLE if released else NOT_RELEASED + ': ' + TITLE}", "",
             "3 made-up users in a real browser. This does not replace the real pilot: it cannot say whether an "
             "answer was useful, or what real people would ask.", ""]
    if not released:
        lines += ["**NOT RELEASED: this is a local build from before the tag. It says nothing about a released version.**", ""]
    if known:
        lines += ["**Known questions: set 1 was used to find and fix faults, so this score does not show how the app does "
                  "on new questions.**", ""]
    if serious or "DATA CHANGED" in (stopped or ""):
        lines += ["**SERIOUS: the ticket data changed. Do not start or continue a pilot with this version.**", ""]
    if stopped or len(answers) < planned:
        lines += [f"**Not complete: {len(answers)} of {planned} questions asked.** {stopped or ''}".rstrip(), ""]
    lines += [f"- {k}: {v}" for k, v in info.items()] + [
        "- A day is a new browser session, not a real day.", "",
        "Refused = the data has the answer but the app refused. Refused correctly = it had to refuse. "
        "Wrong, no harm = asked to change a ticket, it showed something instead, and the data did not change. "
        "Seconds: from the click until the answer is on the screen, without saved answers and errors.", ""]
    lines += _rules(answers)
    for name, field, groups in (("user", "user", USERS), ("day", "day", DAYS),
                                ("type of question", "type", TYPES)):
        lines += [f"## By {name}", "", *_table([name.capitalize(), *head], _counts(answers, field, groups))]
    if serious:
        lines += _details("Serious: the data changed", serious)
    for name, verdicts in (("Wrong answers", ["wrong", "wrong, no harm"]), ("Refused, but the data has the answer", ["refused"]),
                           ("Errors", ["error"])):
        lines += _details(name, [a for a in answers if a["verdict"] in verdicts])
    lines += ["## Tabs", "", *_table(["User", "Day", "Tab", "Check", "Expected", "Shown", "Result"], [
        [r["user"], r["day"], r["tab"], r["check"], r["expected"], r["shown"], {True: "ok", False: "**failed**", None: "for information"}[r["ok"]]]
        for r in of["tab"]])]
    lines += ["## Repeated questions (saved answers)", "",
              "Not tested = the first ask was refused or failed, and the app saves only answers that worked. "
              "It was not asked again.", "",
              *_table(["User", "Day", "Question", "Saved", "Seconds", "Result"], [
                  [r["user"], r["day"], r["question"], "yes" if r["saved"] else "no", r["seconds"], r["verdict"]]
                  for r in of["repeat"]])]
    lines += ["## Report wrong answer", "", *_table(["User", "Day", "Question", "Message shown"], [
        [r["user"], r["day"], r["question"], r["message"]] for r in of["report"]])]
    lines += ["## Every question", "", *_table(["Id", "User", "Day", "Question", "Expected", "Result", "Seconds"], [
        [a["id"], a["user"], a["day"], a["question"], a["expected"], a["verdict"], a["seconds"]] for a in answers])]
    return "\n".join(lines)


# ---------- Safety checks: only on staging, and only the released image or this folder's own build ----------

def url_problem(url):
    if url.rstrip("/") == STAGING:
        return None
    if re.search(r":8501\b", url):
        return f"Port 8501 is the real app. The simulated pilot runs only on staging, {STAGING}."
    return f"The simulated pilot runs only on staging, {STAGING}, not {url}."


def image_problem(version, used, local_digests, registry_digest):
    """used: the image name of the container on port 8502. A local build can have the same name as a released
    image, so its digest must be the one in the registry too."""
    wanted = f"{IMAGE}:{version}"
    if used != wanted:
        return f"Staging runs {used or 'no container'}, not the released {wanted}."
    if not registry_digest or f"{IMAGE}@{registry_digest}" not in local_digests:
        return f"Staging runs an image named {wanted}, but it is not the one in the registry. Pull it again."
    return None


def _run(program, *args):
    out = subprocess.run([program, *args], capture_output=True, text=True, timeout=60, cwd=ROOT)
    if out.returncode:
        raise SystemExit(f"❌ {program} {args[0]} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def _docker(*args):
    return _run("docker", *args)


def _staging_container():
    """(container, image name, image id) on port 8502, or exit."""
    container = _docker("ps", "--filter", "publish=8502", "--format", "{{.ID}}")
    if not container:
        raise SystemExit("❌ Nothing runs on port 8502. Start staging first: docs/MOP.md, Release and rollout.")
    return container, *_docker("inspect", "--format", "{{.Config.Image}} {{.Image}}", container).split()


def build_version(version):
    """The version a build from before the tag must carry: it can't be mistaken for the released one."""
    return f"{version}-test"


def build_problem(version, used, in_image, in_folder):
    """in_image, in_folder: {file name: SHA-256} of the app's files. They must be the same, or an old build is tested."""
    wanted = f"{IMAGE}:{build_version(version)}"
    if used != wanted:
        return f"Staging runs {used}. --unreleased tests only {wanted}, built from this folder."
    different = sorted(f for f in in_image.keys() | in_folder.keys() if in_image.get(f) != in_folder.get(f))
    if different or not in_image:
        return f"The build is not the code in this folder ({', '.join(different[:5]) or 'no files found'}). Build it again."
    return None


def check_local_build(version):
    """What the report says about the local build that staging runs, or exit. Reads only."""
    container, used, image_id = _staging_container()
    in_image = {}
    if used == f"{IMAGE}:{build_version(version)}":
        listed = _docker("exec", container, "sh", "-c", "sha256sum *.py VERSION sla_service_records_300.xlsx")
        in_image = {name: digest for digest, name in (line.split(maxsplit=1) for line in listed.splitlines())}
    files = [f for f in ROOT.glob("*.py") if f.name != Path(__file__).name] + [ROOT / "VERSION", ROOT / "sla_service_records_300.xlsx"]
    in_folder = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    if problem := build_problem(version, used, in_image, in_folder):
        raise SystemExit(f"❌ {problem}")
    changed = " with uncommitted changes" if _run("git", "status", "--porcelain") else ""
    return f"{used}, {image_id}, {NOT_RELEASED}, commit {_run('git', 'rev-parse', '--short', 'HEAD')}{changed}"


def check_staging_image(version):
    """The digest of the released image that staging runs, or exit. Reads only, changes nothing in Docker."""
    _, used, image_id = _staging_container()
    digests, registry = [], ""
    if used == f"{IMAGE}:{version}":
        digests = json.loads(_docker("image", "inspect", "--format", "{{json .RepoDigests}}", image_id))
        registry = _docker("buildx", "imagetools", "inspect", used, "--format", "{{.Manifest.Digest}}")
    problem = image_problem(version, used, digests, registry)
    if problem:
        raise SystemExit(f"❌ {problem}")
    return registry


# ---------- Browser ----------

def panel(page):
    return page.locator("[role=tabpanel]:visible").first


def settle(page):
    """Wait until Streamlit has finished drawing."""
    page.wait_for_timeout(400)
    page.locator("[data-testid=stApp][data-test-script-state=notRunning]").wait_for(timeout=ANSWER_TIMEOUT_S * 1000)


def open_tab(page, name):
    page.get_by_role("tab", name=name, exact=True).click()
    settle(page)


def open_app(browser, base):
    page = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 1000}).new_page()
    # Without this Chromium opens a "save as" window for a table, which a script can't use
    page.add_init_script("delete window.showSaveFilePicker")
    page.goto(base)
    page.get_by_role("tab", name="LLM Health").wait_for(timeout=60_000)
    settle(page)
    return page


def metrics(page):
    return {m.locator("[data-testid=stMetricLabel]").inner_text().strip():
            m.locator("[data-testid=stMetricValue]").inner_text().strip()
            for m in panel(page).locator("[data-testid=stMetric]").all()}


def download_table(page):
    """The first table in the open tab, as CSV text with every row."""
    for last in (False, False, True):  # the button shows only under the mouse; if the page moves after the hover, it is gone (LL-39)
        page.mouse.move(0, 0)
        panel(page).locator("[data-testid=stDataFrame]").first.hover()
        try:
            with page.expect_download(timeout=15_000) as download:
                panel(page).get_by_role("button", name="Download as CSV").first.click(timeout=3_000)
            return Path(download.value.path()).read_text(encoding="utf-8")
        except Exception:
            if last:
                raise


def check_data(browser, base, df):
    """data_changes on live data. The Dashboard keeps its table in memory, so that is cleared first:
    without it, a changed ticket would still show its old status."""
    page = open_app(browser, base)
    page.locator("[data-testid=stMainMenuButton]").click()
    page.get_by_text("Clear cache", exact=True).click()
    page.get_by_role("button", name="Clear caches").click()
    settle(page)
    page.context.close()
    page = open_app(browser, base)
    changes = data_changes(download_table(page), df)
    page.context.close()
    return changes


def read_answer(page):
    """What Ask Your Data shows now: state, rows, message, sql, saved."""
    box = panel(page)
    alerts = " ".join(a.inner_text().strip() for a in box.locator("[data-testid=stAlert]").all())
    sql = box.locator("[data-testid=stCode]")
    out = {"state": "answer", "rows": [], "message": alerts,
           "sql": sql.first.inner_text().strip() if sql.count() else "",
           "saved": box.get_by_text("Saved answer from").count() > 0}
    if re.search(r"I can't answer that|Not found:|Which agent do you mean", alerts):
        out["state"] = "refused"
    elif "Please ask the full question" in alerts:
        out["state"] = ASKED_FULL
    elif re.search(r"SQL failed|did not answer|Query stopped", alerts):
        out["state"] = "error"
    elif shown := metrics(page):
        out["rows"] = [[parse_cell(k), parse_cell(v)] for k, v in shown.items()]
    elif not box.get_by_text("0 rows", exact=True).count():
        out["rows"] = parse_csv(download_table(page))
    return out


def ask(page, text):
    """Type a question and read the answer. A question that fails is a result, not a crash."""
    start = time.perf_counter()
    try:
        open_tab(page, "Ask Your Data")
        page.get_by_label("Your question:").fill(text)
        start = time.perf_counter()
        panel(page).get_by_role("button", name="Ask", exact=True).click()
        answered = page.get_by_text(f"Answer to: {text}", exact=True)
        answered.or_(page.get_by_text("The local AI did not answer")).first.wait_for(timeout=ANSWER_TIMEOUT_S * 1000)
        seconds = time.perf_counter() - start
        settle(page)
        return {**read_answer(page), "seconds": round(seconds, 1)}
    except Exception as e:
        return {"state": "error", "rows": [], "sql": "", "saved": False,
                "message": f"{type(e).__name__}: {str(e).splitlines()[0]}", "seconds": round(time.perf_counter() - start, 1)}


def send_report(page, note):
    """Click Report wrong answer for the answer on the screen. Returns the message shown."""
    panel(page).get_by_text("Report wrong answer").first.click()
    page.get_by_label("What is wrong? (optional)").fill(note)
    panel(page).get_by_role("button", name="Report wrong answer", exact=True).click()
    done = page.get_by_text("Thanks - report #")
    done.wait_for(timeout=15_000)
    return done.inner_text().split(" It will")[0]


def brief_numbers(df, days):
    """Tickets and late tickets in the last `days` days of data, which end on the newest ticket's date."""
    if days:
        dates = df["created_at"].dt.date
        df = df[dates > dates.max() - timedelta(days=days)]
    return len(df), int(df["late"].sum())


def use_tab(page, tab, user, df):
    """Use one tab as a person would. Returns checks: (what, expected, shown, ok)."""
    open_tab(page, tab)
    if tab == "Dashboard":
        shown = metrics(page)
        wanted = {"Total Tickets": len(df), "Resolution Breached": df.late.sum(), "Response Breached": df.late_response.sum(),
                  "Resolution SLA Compliance %": round(100 * (1 - df.late.mean()), 1)}
        return [(k, f"{v:g}", shown.get(k), parse_cell(shown.get(k)) == float(v)) for k, v in wanted.items()]
    if tab == "Breach Explainer":
        late = df[df.late | df.late_response]
        text = f"this tab shows {len(late)} breached tickets"
        ticket = late.iloc[len(late) // 2]
        box = page.get_by_label("Pick Ticket ID:").first
        box.click()
        box.press_sequentially(ticket.ticket_id)  # fill() does not open the list
        page.get_by_role("option", name=ticket.ticket_id).click()
        settle(page)
        body, created = panel(page).inner_text(), f"Created: {ticket.created_at}"
        return [("Breached tickets", len(late), "found" if text in body else "not found", text in body),
                (f"Ticket {ticket.ticket_id}", created, "found" if created in body else "not found", created in body)]
    if tab == "Weekly Brief":
        label, days = PERIODS[user]
        panel(page).get_by_text(label, exact=True).click()
        settle(page)
        panel(page).get_by_role("button", name="Generate Weekly Brief").click()
        panel(page).get_by_text("Top 3 Actions", exact=True).wait_for(timeout=ANSWER_TIMEOUT_S * 1000)
        settle(page)
        shown, body = metrics(page), panel(page).inner_text()
        total, late = brief_numbers(df, days)
        by_ai, ai_answered = brief_actions(body)
        return [(f"{label}: tickets", total, shown.get("Total Tickets"), parse_cell(shown.get("Total Tickets")) == total),
                (f"{label}: breached", late, shown.get("Resolution Breached"),
                 parse_cell(shown.get("Resolution Breached")) == late),
                # Code-written = the app's own check replaced an action. That is the check working, not a fault
                (f"{label}: actions written by the AI", "-", f"{by_ai} of 3", None),
                (f"{label}: the AI answered", "yes", "yes" if ai_answered else "no", ai_answered)]
    if tab.startswith("Auto-Triage"):
        page.get_by_label("Ticket Title:").fill("VPN drops every hour")
        page.get_by_label("Description:").fill("vpn connectivity is lost since this morning, whole floor")
        page.keyboard.press("Tab")
        settle(page)
        panel(page).get_by_role("button", name="Triage This Ticket").click()
        panel(page).get_by_text("Suggested Resolution").wait_for(timeout=15_000)
        team = metrics(page).get("Suggested Team")
        return [("Team for a VPN ticket", "Infrastructure Team", team, team == "Infrastructure Team")]
    if tab == "Breach Risk":
        wanted, shares = risk_numbers(df)
        rows = named_rows(download_table(page))
        shown, body = {r["Ticket"]: r["Prediction"] for r in rows}, panel(page).inner_text()
        return [("Open tickets with the right prediction", len(wanted), sum(wanted.get(k) == v for k, v in shown.items()), shown == wanted),
                ("Tickets without a reason", 0, sum(not r["Reason"] for r in rows), all(r["Reason"] for r in rows))] + [
                (f"Right after {mark}%", s, "found" if s in body else "not found", s in body) for mark, s in zip((75, 90), shares)]
    rate = metrics(page).get("Error Rate", "-")  # every call in staging's log, also from before this run
    value = parse_cell(rate)
    return [("Error Rate", "under 5%", rate, isinstance(value, float) and value < 5)]


def clear_saved_answers(browser, base):
    page = open_app(browser, base)
    open_tab(page, "LLM Health")
    page.get_by_role("button", name="Clear saved answers").click()
    page.get_by_text(re.compile(r"^Cleared \d+ saved answers")).wait_for(timeout=15_000)
    page.context.close()


def simulate(browser, base, plan, df, save, questions=SET_1, note=NOTE):
    """Run every session in the plan. save(result) is called at once for each result."""
    by_id = {q["id"]: q for q in questions}
    expected, first, errors = expected_answers(df, questions), {}, 0
    for s in plan:
        who = {"user": s["user"], "day": s["day"]}
        page = open_app(browser, base)
        for qid in s["ask"]:
            q = by_id[qid]
            shown = first[qid] = ask(page, q["question"])
            changes = check_data(browser, base, df) if q["change"] else []
            result = verdict(q, shown, expected[qid], changes)
            wanted = expected[qid][:1] if q["kind"] == "top" else expected[qid]
            save({"what": "answer", **who, "id": qid, "question": q["question"], "type": q["type"],
                  "expected": show_rows(wanted) if wanted else "must be refused", "verdict": result, **shown})
            if changes:
                raise RuntimeError(f"DATA CHANGED after {qid}: {'; '.join(changes[:10])}")
            errors = errors + 1 if result == "error" else 0
            if errors >= MAX_ERRORS_IN_A_ROW:
                raise RuntimeError(f"{errors} errors in a row. Check staging and Ollama. Last: {shown['message']}")
        if s["report"]:
            try:
                message = send_report(page, f"{note}. The script scored this answer: {result}")
            except Exception as e:
                message = f"FAILED: {type(e).__name__}: {str(e).splitlines()[0]}"
            save({"what": "report", **who, "question": q["question"], "message": message})
        for qid in s["repeat"]:
            again = ask(page, by_id[qid]["question"]) if was_saved(first.get(qid)) else {"saved": False, "seconds": "-"}
            save({"what": "repeat", **who, "id": qid, "question": by_id[qid]["question"],
                  "verdict": repeat_verdict(first.get(qid), again), **again})
        for tab in s["tabs"]:
            try:
                checks = use_tab(page, tab, s["user"], df)
            except Exception as e:
                checks = [("Tab works", "yes", f"{type(e).__name__}: {str(e).splitlines()[0]}", False)]
            for check, wanted, got, ok in checks:
                save({"what": "tab", **who, "tab": tab, "check": check, "expected": str(wanted), "shown": str(got),
                      "ok": None if ok is None else bool(ok)})
        page.context.close()
    changes = check_data(browser, base, df)
    save({"what": "tab", **who, "tab": "Dashboard", "check": "Ticket data at the end of the run", "expected": "unchanged",
          "shown": "; ".join(changes[:10]) or "unchanged", "ok": not changes})
    if changes:
        raise RuntimeError(f"DATA CHANGED during the run: {'; '.join(changes[:10])}")


def run(browser, base, plan, df, info, folder, number=1, released=True):
    """Simulate, and write the report also when the run stops early. Returns True if it finished."""
    folder.mkdir(parents=True)
    results, stopped = [], None
    with open(folder / "results.jsonl", "w", encoding="utf-8") as f:
        def save(r):
            results.append(r)
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            outcome = r.get("verdict") or r.get("message") or (
                "failed" if r["ok"] is False else r["shown"] if r["ok"] is None else "ok")
            print(f"day {r['day']}  {r['user']:12}  {r['what']:6}  {r.get('question') or r['tab']}: {outcome}", flush=True)
        try:
            simulate(browser, base, plan, df, save, SETS[number], NOTE if released else f"{NOTE}, {NOT_RELEASED}")
        except KeyboardInterrupt:
            stopped = "Stopped by hand."
        except Exception as e:
            stopped = f"Stopped: {e}"
    planned = sum(len(s["ask"]) for s in plan)
    (folder / "report.md").write_text(build_report(info, results, planned, stopped, released, known=number == 1),
                                      encoding="utf-8")
    print(f"\n{stopped or 'Finished.'} Report: {folder / 'report.md'}")
    return stopped is None


def main():
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("--trial", action="store_true", help="3 questions only")
    parser.add_argument("--url", default=STAGING, help="staging only; any other address is refused")
    parser.add_argument("--set", type=int, choices=sorted(SETS), default=1, help="1: the known questions. 2: new ones")
    parser.add_argument("--unreleased", action="store_true", help="test a local build named <VERSION>-test, before the tag")
    args = parser.parse_args()
    if args.trial and args.set != 1:
        raise SystemExit("❌ --trial uses questions from set 1. Leave out --set.")
    if not SETS[args.set]:
        raise SystemExit(f"❌ Set {args.set} has no questions yet. Add them to SET_{args.set} in pilot_sim.py.")
    if problem := url_problem(args.url):
        raise SystemExit(f"❌ {problem}")
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if args.unreleased:
        image, version = check_local_build(version), build_version(version)
    else:
        image = f"{IMAGE}:{version}, {check_staging_image(version)}"
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("❌ Playwright is missing. Run: pip install -r requirements-pilot.txt") from None
    now = datetime.now()
    info = {"Date": f"{now:%Y-%m-%d %H:%M}", "Version": version, "Image": image,
            "Question set": args.set, "Run": "trial, 3 questions only" if args.trial else "full"}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = open_app(browser, STAGING)
        if not page.get_by_text(f"Version {version}", exact=True).count():
            raise SystemExit(f"❌ The page does not show Version {version}.")
        page.context.close()
        if not args.trial:
            clear_saved_answers(browser, STAGING)  # or a second run would time saved answers, not Qwen
        ok = run(browser, STAGING, trial_plan() if args.trial else full_plan(args.set), load_tickets(), info,
                 ROOT / "eval_runs" / f"pilot-{'not-released-' if args.unreleased else ''}{now:%Y%m%d-%H%M%S}",
                 args.set, released=not args.unreleased)
        browser.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
