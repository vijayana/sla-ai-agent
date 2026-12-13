# auto_triage.py - Auto-Triage + Resolution Suggester
import sqlite3
import pandas as pd
import re

DB = "itsm.db"

# --- Keyword rules learned from your data ---
TEAM_RULES = {
    "Customer Operations": ["billing", "invoice", "payment", "account", "refund", "charge", "subscription"],
    "Technical Support": ["login", "password", "error", "crash", "bug", "not working", "failed", "timeout", "slow"],
    "IT Infrastructure": ["server", "network", "down", "outage", "vpn", "database", "deployment"],
    "Customer Success": ["onboarding", "training", "how to", "request", "access", "feature"],
}

PRIORITY_RULES = [
    ("P1 - Critical", ["outage", "down", "payment failed", "data loss", "security", "breach", "cannot login", "system down"]),
    ("P2 - High", ["error", "failed", "not working", "crash", "urgent", "blocked"]),
    ("P3 - Medium", ["slow", "delay", "incorrect", "billing", "invoice"]),
]

SUGGESTIONS = {
    "Billing & Account": "Check invoice in billing system, verify payment gateway logs, then refund / re-issue invoice if needed.",
    "Technical Issue": "Reproduce error, check logs, clear cache / reset, escalate to Engineering if reproducible.",
    "Access & Login": "Reset password, verify MFA, check account lock status in IAM.",
    "Performance": "Check server load, DB slow queries, restart service if needed.",
}

def predict_triage(title, description, category=""):
    text = f"{title} {description} {category}".lower()

    # Priority
    priority = "P4 - Low"
    reason_prio = "No urgent keywords found"
    for prio, keywords in PRIORITY_RULES:
        for kw in keywords:
            if kw in text:
                priority = prio
                reason_prio = f"Keyword found: '{kw}'"
                break
        if priority != "P4 - Low":
            break

    # Team
    best_team = "Technical Support"
    best_score = 0
    for team, keywords in TEAM_RULES.items():
        score = sum(1 for kw in keywords if kw in text)
        if score > best_score:
            best_score = score
            best_team = team

    # Category override for team
    if "billing" in text or "account" in text:
        best_team = "Customer Operations"
    if "server" in text or "network" in text or "outage" in text:
        best_team = "IT Infrastructure"

    return best_team, priority, reason_prio

def find_similar(category, team, limit=3):
    try:
        conn = sqlite3.connect(DB)
        df = pd.read_sql_query("SELECT * FROM tickets", conn)
        conn.close()
    except Exception:
        return pd.DataFrame()

    # Filter by same category first, then same team
    sim = df[df["category"].astype(str).str.lower() == str(category).lower()]
    if sim.empty:
        sim = df[df["assigned_team"].astype(str) == team]
    if sim.empty:
        sim = df

    # Prefer resolved / breached examples
    if "status" in sim.columns:
        sim = sim.sort_values(by="actual_resolution_mins", ascending=False)
    return sim.head(limit)

def get_suggestion(category, team):
    for key, val in SUGGESTIONS.items():
        if key.lower() in str(category).lower():
            return val
    return f"Assign to {team}, check similar past tickets below, verify logs, and update customer within SLA."