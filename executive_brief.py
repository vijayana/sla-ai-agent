# executive_brief.py - Weekly Executive Brief logic
# Uses same Ollama + Qwen2.5:7b, same config.py - no data leaves machine

import sqlite3
import pandas as pd
from datetime import date, timedelta
from config import OLLAMA_MODEL, OLLAMA_URL, TICKETS_DB
from llm_log import LLMCall
from prompts import DATA_RULE, clean_counts
from answer_checks import check_action
from config import KNOWN_VALUES
import requests
import sys
import llm_cache

DB_PATH = TICKETS_DB

def get_weekly_stats(days=7):
    """Get KPI numbers for the last N calendar days of data, or all data if days=None.

    The window ends on the newest ticket's date, not today, so a dataset that
    stopped some time ago still shows its final week.
    """
    conn = sqlite3.connect(DB_PATH)

    if days is None:
        df = pd.read_sql("SELECT * FROM tickets", conn)
        label = "All data"
    else:
        newest = conn.execute("SELECT MAX(date(created_at)) FROM tickets").fetchone()[0]
        if newest is None:
            df = pd.read_sql("SELECT * FROM tickets WHERE 0", conn)
            label = f"Last {days} days of data (no tickets)"
        else:
            end_date = date.fromisoformat(newest)
            start_date = end_date - timedelta(days=days - 1)
            query = """
            SELECT * FROM tickets
            WHERE date(created_at) BETWEEN date(?) AND date(?)
            """
            df = pd.read_sql(query, conn, params=[start_date.isoformat(), end_date.isoformat()])
            label = f"Last {days} days of data ({start_date.isoformat()} to {end_date.isoformat()})"

    conn.close()

    if len(df) == 0:
        return None, label, df

    total = len(df)
    breached = len(df[df['resolution_sla_status'].str.lower().str.contains('breach', na=False)])
    compliance = round((total - breached) / total * 100, 1) if total > 0 else 0
    avg_res = round(df['actual_resolution_mins'].mean(), 1) if 'actual_resolution_mins' in df else 0
    avg_csat = round(df['csat_score_1_5'].mean(), 2) if 'csat_score_1_5' in df else 0

    stats = {
        'period': label,
        'total': total,
        'breached': breached,
        'compliance': compliance,
        'avg_resolution': avg_res,
        'avg_csat': avg_csat,
    }

    return stats, label, df

def get_breach_breakdown(df):
    """Breach breakdown by team / priority / category. Not cut to a top 5, so a tie for first is never cut off."""
    breached_df = df[df['resolution_sla_status'].str.lower().str.contains('breach', na=False)]

    by_team = breached_df['assigned_team'].value_counts().to_dict() if len(breached_df) > 0 else {}
    by_priority = breached_df['priority'].value_counts().to_dict() if len(breached_df) > 0 else {}
    by_category = breached_df['category'].value_counts().to_dict() if len(breached_df) > 0 else {}

    return {
        'by_team': by_team,
        'by_priority': by_priority,
        'by_category': by_category,
    }


def _join(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _most(counts):
    """Names tied for the highest count, and that count: (['Cloud Ops', 'IAM Support'], 6)."""
    top = max(counts.values())
    return [k for k, n in counts.items() if n == top], top


def _cleaned(breakdown):
    # Names come from tickets: only allow-listed values are written, anything else is UNRECOGNISED
    return {col: clean_counts(breakdown[key], col) for key, col in
            (("by_team", "assigned_team"), ("by_priority", "priority"), ("by_category", "category"))}


def write_summary(stats, breakdown):
    """The Executive Summary, written by code from the numbers. No LLM, so it can't name the wrong team."""
    t, b = stats['total'], stats['breached']
    lines = [f"{stats['period']}: {t} ticket{'' if t == 1 else 's'}, {b} breached the resolution SLA, {stats['compliance']}% compliance."]
    res, csat = stats['avg_resolution'], stats['avg_csat']
    lines.append(("No resolution times" if pd.isna(res) else f"Average resolution {res} mins") + ", "
                 + ("no CSAT scores." if pd.isna(csat) else f"CSAT {csat} / 5."))
    if b == 0:
        lines.append("No tickets breached the resolution SLA.")
    else:
        most = []
        for label, counts in zip(("team", "priority", "category"), _cleaned(breakdown).values()):
            if counts:
                names, n = _most(counts)
                most.append(f"{label} {_join(names)} ({n}{' each' if len(names) > 1 else ''})")
        if most:
            lines.append("Most breaches: " + "; ".join(most) + ".")
    return " ".join(lines)


ACTIONS_HEADING = "TOP 3 ACTIONS:"
FAILED = "Code-written (the AI's action failed a check): "
NO_AI = "Code-written (the AI is not available): "
NO_BREACH = "Code-written (no breaches in this period): "
SAFE_ACTIONS = ["Review the breached tickets of {team} with its team lead.",
                "Check the open and At Risk tickets of {team} every day.",
                "Ask {team} what slowed its breached tickets, and fix the first cause."]
SAFE_NO_BREACH = ["Review At Risk tickets with team leads before they breach.",
                  "Keep the current triage rules, and check them with team leads.",
                  "Ask customers with low CSAT what went wrong."]


def safe_actions(breakdown):
    """Three actions written by code, for real teams in breach order."""
    teams = [t for t in _cleaned(breakdown)["assigned_team"] if t in KNOWN_VALUES["assigned_team"]]
    if not teams:
        return list(SAFE_NO_BREACH)
    return [a.format(team=teams[min(i, len(teams) - 1)]) for i, a in enumerate(SAFE_ACTIONS)]


def parse_actions(text):
    """The numbered lines after TOP 3 ACTIONS:, or [] when the heading is missing."""
    if ACTIONS_HEADING not in text:
        return []
    actions = []
    for line in text.split(ACTIONS_HEADING, 1)[1].split("\n"):
        line = line.strip()
        if line and (line[0].isdigit() or line.startswith("-")):
            cleaned = line.lstrip("123.- ").strip()
            if cleaned:
                actions.append(cleaned)
    return actions[:3]


def checked_actions(text, prompt, breakdown):
    """Three actions to show, and whether all three are the AI's own. Each AI action is checked in code;
    a failed or missing one is replaced by a code-written action, labelled so the reader can see it."""
    teams = {k: n for k, n in _cleaned(breakdown)["assigned_team"].items() if k in KNOWN_VALUES["assigned_team"]}
    top_teams = _most(teams)[0] if teams else []
    ai = parse_actions(text)
    safe = safe_actions(breakdown)
    shown = []
    for i in range(3):
        problems = check_action(ai[i], prompt, top_teams) if i < len(ai) else ["missing"]
        if problems:
            print(f"Weekly Brief action {i + 1} replaced: {'; '.join(problems)}", file=sys.stderr)
            shown.append(FAILED + safe[i])
        else:
            shown.append(ai[i])
    return shown, len(ai) == 3 and not any(a.startswith(FAILED) for a in shown)


def generate_brief_narrative(stats, breakdown, refresh=False, cache_info=None):
    """Executive Summary written by code, Top 3 Actions by the local LLM and checked in code."""
    summary = write_summary(stats, breakdown)
    if stats['breached'] == 0:  # every action must name a breaching team, so there is nothing to ask the AI
        return summary, [NO_BREACH + a for a in SAFE_NO_BREACH]
    # Team and category names come from tickets: clean them before they enter the prompt
    teams, prios, cats = _cleaned(breakdown).values()
    prompt = f"""You are an SLA manager writing the Top 3 Actions of an Executive Brief.
The summary of the numbers is already written. Write only the actions, in plain English, for a non-technical boss.
An SLA breach means a ticket was handled late. It is not a security incident.
{DATA_RULE}

<data>
Period: {stats['period']}
Total tickets: {stats['total']}
Breached: {stats['breached']}
Compliance: {stats['compliance']}%
Avg resolution: {stats['avg_resolution']} mins
Avg CSAT: {stats['avg_csat']} / 5
Breaches by team: {teams}
Breaches by priority: {prios}
Breaches by category: {cats}
</data>

Each action must name one team from "Breaches by team".
Write no numbers, no counts, no targets, no percentages and no deadlines. Say what to do.

Write EXACTLY in this format:

TOP 3 ACTIONS:
1. [concrete action with team name]
2. [concrete action with team name]
3. [concrete action with team name]
"""

    options = {"temperature": 0.3}
    try:
        text = llm_cache.lookup("weekly_brief", OLLAMA_MODEL, options, prompt, refresh, cache_info)
        if text is None:
            with LLMCall("weekly_brief", OLLAMA_MODEL, prompt) as call:
                response = requests.post(
                    f"{OLLAMA_URL}/api/generate",
                    json={
                        "model": OLLAMA_MODEL,
                        "prompt": prompt,
                        "stream": False,
                        "options": options
                    },
                    timeout=120
                )
                data = response.json()
                call.done(data)
            text = data.get("response", "").strip()
            if data.get("error") or not text:
                return summary, [NO_AI + a for a in safe_actions(breakdown)]
            actions, all_ai = checked_actions(text, prompt, breakdown)
            # Save only three actions that all passed: never a replaced or fallback action
            if all_ai and not data.get("error"):
                llm_cache.save("weekly_brief", OLLAMA_MODEL, options, prompt, text)
            return summary, actions
        return summary, checked_actions(text, prompt, breakdown)[0]  # a saved answer is checked again
    except Exception:
        return summary, [NO_AI + a for a in safe_actions(breakdown)]


def get_breached_tickets(df, limit=10):
    """Return top breached tickets for table"""
    breached = df[df['resolution_sla_status'].str.lower().str.contains('breach', na=False)]
    cols = ['ticket_id', 'client_account', 'assigned_team', 'priority', 'category', 'resolution_sla_status']
    cols = [c for c in cols if c in breached.columns]
    return breached[cols].head(limit)