# executive_brief.py - Weekly Executive Brief logic
# Uses same Ollama + Qwen2.5:7b, same config.py - no data leaves machine

import sqlite3
import pandas as pd
from datetime import date, timedelta
from config import OLLAMA_MODEL, OLLAMA_URL
from llm_log import LLMCall
from prompts import DATA_RULE, clean_counts
import requests
import llm_cache

DB_PATH = "itsm.db"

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
    """Breach breakdown by team / priority / category"""
    breached_df = df[df['resolution_sla_status'].str.lower().str.contains('breach', na=False)]

    by_team = breached_df['assigned_team'].value_counts().head(5).to_dict() if len(breached_df) > 0 else {}
    by_priority = breached_df['priority'].value_counts().to_dict() if len(breached_df) > 0 else {}
    by_category = breached_df['category'].value_counts().head(5).to_dict() if len(breached_df) > 0 else {}

    return {
        'by_team': by_team,
        'by_priority': by_priority,
        'by_category': by_category,
    }

def generate_brief_narrative(stats, breakdown, refresh=False, cache_info=None):
    """Ask local LLM for 3-4 line Executive Summary + Top 3 Actions"""
    # Team and category names come from tickets: clean them before they enter the prompt
    teams = clean_counts(breakdown["by_team"], "assigned_team")
    prios = clean_counts(breakdown["by_priority"], "priority")
    cats = clean_counts(breakdown["by_category"], "category")
    prompt = f"""You are an SLA manager writing an Executive Brief.
Write in plain English, for a non-technical boss. Be concise and concrete.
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

Name the period from the Period line. Write "this week" only if it is the last 7 days.
Use only numbers from the data. Do not invent targets, percentages or deadlines.

Write EXACTLY in this format:

EXECUTIVE SUMMARY:
[3-4 lines only]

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
            # Save only a well-formed brief: malformed text gets default actions, a fallback
            if "TOP 3 ACTIONS:" in text and not data.get("error"):
                llm_cache.save("weekly_brief", OLLAMA_MODEL, options, prompt, text)

        if "TOP 3 ACTIONS:" in text:
            parts = text.split("TOP 3 ACTIONS:")
            summary = parts[0].replace("EXECUTIVE SUMMARY:", "").strip()
            actions_text = parts[1].strip()
            actions = []
            for line in actions_text.split("\n"):
                line = line.strip()
                if line and (line[0].isdigit() or line.startswith("-")):
                    cleaned = line.lstrip("123.- ").strip()
                    if cleaned:
                        actions.append(cleaned)
            if len(actions) < 3:
                actions = actions + ["Review breached tickets with team leads"] * (3 - len(actions))
            return summary, actions[:3]
        else:
            return text, ["Review breached tickets with team leads", "Coach lowest compliance team on triage", "Check P1 tickets daily"]
    except Exception:
        fallback_summary = f"{stats['period']}: we handled {stats['total']} tickets with {stats['compliance']}% compliance. {stats['breached']} tickets breached SLA. Average resolution was {stats['avg_resolution']} mins with CSAT {stats['avg_csat']}/5."
        fallback_actions = ["Review breached tickets with team leads", "Coach lowest compliance team on triage", "Check P1 tickets daily"]
        return fallback_summary, fallback_actions

def get_breached_tickets(df, limit=10):
    """Return top breached tickets for table"""
    breached = df[df['resolution_sla_status'].str.lower().str.contains('breach', na=False)]
    cols = ['ticket_id', 'client_account', 'assigned_team', 'priority', 'category', 'resolution_sla_status']
    cols = [c for c in cols if c in breached.columns]
    return breached[cols].head(limit)