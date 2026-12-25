# auto_triage.py - Auto-Triage + Resolution Suggester (Rule-Based)
import sqlite3
import pandas as pd
import re

from config import TICKETS_DB

DB = TICKETS_DB

def _whole_word(text, kw):
    return re.search(r"\b" + re.escape(kw.lower()) + r"\b", text.lower()) is not None

REAL_TEAMS = [
    "SecOps Team",
    "DBA Operations",
    "Customer Operations",
    "IAM Support",
    "Engineering Tier 2",
    "Cloud Ops",
    "Infrastructure Team",
    "Field Services",
]

# Category -> Real Team (exact mapping)
CATEGORY_TO_TEAM = {
    "Security & Compliance": "SecOps Team",
    "Database & Storage": "DBA Operations",
    "Billing & Account": "Customer Operations",
    "Access & Permissions": "IAM Support",
    "Application Bug": "Engineering Tier 2",
    "Cloud Infrastructure": "Cloud Ops",
    "Network & Connectivity": "Infrastructure Team",
    "Hardware & Endpoint": "Field Services",
}

TEAM_RULES = {
    "Customer Operations": ["billing", "invoice", "payment", "account", "refund", "charge", "subscription"],
    "IAM Support": ["login", "password", "cannot login", "cannot log in", "locked out", "mfa", "reset password", "access", "account locked", "permissions", "permission"],
    "Engineering Tier 2": ["error", "crash", "bug", "not working", "failed", "timeout", "slow", "application", "software"],
    "Infrastructure Team": ["server", "network", "outage", "vpn", "system down", "server down", "connectivity"],
    "DBA Operations": ["database", "db", "sql", "slow query", "query", "storage"],
    "Cloud Ops": ["cloud", "deployment", "aws", "azure", "kubernetes", "docker"],
    "SecOps Team": ["data breach", "security breach", "security incident", "malware", "phishing", "vulnerability", "compliance"],
    "Field Services": ["hardware", "device", "laptop", "printer", "monitor", "keyboard", "cable", "onsite", "on-site", "endpoint"],
}

PRIORITY_RULES = [
    ("P1 - Critical", ["system down", "server down", "outage", "payment failed", "data loss", "data breach", "security breach", "security incident", "cannot login", "cannot log in", "system is down"]),

    ("P2 - High", ["error", "failed", "not working", "crash", "urgent", "blocked", "phishing", "malware", "security incident"]),
    
    ("P3 - Medium", ["slow", "delay", "incorrect", "billing", "invoice"]),
]

SUGGESTIONS = {
    "Billing & Account": "Check invoice in billing system, verify payment gateway logs, then refund / re-issue invoice if needed.",
    "Access & Permissions": "Reset password, verify MFA, check account lock status and permissions in IAM.",
    "Application Bug": "Reproduce error, check app logs, clear cache / reset, escalate to Engineering if reproducible.",
    "Database & Storage": "Check DB slow queries, server load, storage capacity, restart service if needed.",
    "Network & Connectivity": "Check VPN / network status, ping server, check outage board, restart router / switch if needed.",
    "Hardware & Endpoint": "Check device power / cables, run diagnostics, replace part if faulty, log asset tag.",
    "Cloud Infrastructure": "Check cloud console, deployment logs, scaling / resource limits, rollback if bad deploy.",
    "Security & Compliance": "Isolate account/device, reset credentials, check audit logs, escalate to SecOps Team immediately.",
}

def predict_triage(title, description, category=""):
    # FIX: Priority uses ONLY title + description, NOT category
    text_prio = f"{title} {description}".lower()
    text = f"{title} {description} {category}".lower()

    priority = "P4 - Low"
    reason_prio = "No urgent keywords found"
    for prio, keywords in PRIORITY_RULES:
        for kw in keywords:
            if _whole_word(text_prio, kw):
                priority = prio
                reason_prio = f"Keyword found: '{kw}'"
                break
        if priority != "P4 - Low":
            break

    # Team: Category wins first
    best_team = CATEGORY_TO_TEAM.get(category, "Customer Operations")

    if category not in CATEGORY_TO_TEAM:
        best_score = 0
        for team, keywords in TEAM_RULES.items():
            score = sum(1 for kw in keywords if _whole_word(text, kw))
            if score > best_score:
                best_score = score
                best_team = team

        # FIX: Login / SecOps overrides ONLY when no category chosen
        if _whole_word(text, "login") or _whole_word(text, "password") or _whole_word(text, "cannot login") or _whole_word(text, "mfa"):
            best_team = "IAM Support"
        if _whole_word(text, "data breach") or _whole_word(text, "security breach") or _whole_word(text, "security incident") or _whole_word(text, "phishing") or _whole_word(text, "malware"):
            best_team = "SecOps Team"

    if best_team not in REAL_TEAMS:
        best_team = "Customer Operations"

    return best_team, priority, reason_prio

def find_similar(category, team, limit=3):
    try:
        conn = sqlite3.connect(DB)
        df = pd.read_sql_query("SELECT * FROM tickets", conn)
        conn.close()
    except Exception:
        return pd.DataFrame()

    sim = df[df["category"].astype(str).str.lower() == str(category).lower()]
    if sim.empty:
        sim = df[df["assigned_team"].astype(str) == team]
    if sim.empty:
        sim = df

    if "resolution_sla_status" in sim.columns:
        met = sim[sim["resolution_sla_status"].astype(str).str.lower() == "met"]
        if not met.empty:
            sim = met

    if "actual_resolution_mins" in sim.columns:
        sim = sim.sort_values(by="actual_resolution_mins", ascending=True)
    return sim.head(limit)

def get_suggestion(category, team):
    if category in SUGGESTIONS:
        return SUGGESTIONS[category]
    for key, val in SUGGESTIONS.items():
        if key.lower() in str(category).lower():
            return val
    return f"Assign to {team}, check similar past tickets below, verify logs, and update customer within SLA."