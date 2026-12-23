"""Shared RAG helpers - pure logic, no model or Ollama, so it can be unit-tested.

Row layout (from rag_build.py's SELECT):
0 ticket_id, 1 client_account, 2 priority, 3 category, 4 assigned_team,
5 assigned_agent, 6 channel, 7 status, 8 csat_score_1_5
"""
import pickle
import re
from collections import Counter

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

ROW_COLUMNS = ("ticket_id", "client_account", "priority", "category", "assigned_team",
               "assigned_agent", "channel", "status", "csat_score_1_5")
INDEX_PATH = "rag_index.pkl"
MODEL_NAME = "all-MiniLM-L6-v2"

# Plain-English meaning of each category, so search matches meaning, not labels
CATEGORY_HINTS = {
    "Access & Permissions": "login, password reset, MFA, account locked, access request, permissions",
    "Application Bug": "app error, crash, bug, feature not working",
    "Billing & Account": "invoice, payment, charge, refund, billing",
    "Cloud Infrastructure": "cloud, server, VM, deployment, scaling",
    "Database & Storage": "database, slow query, storage, disk full, backup",
    "Hardware & Endpoint": "laptop, desktop, printer, device not working",
    "Network & Connectivity": "network, VPN, wifi, connectivity, outage",
    "Security & Compliance": "phishing, malware, security incident, compliance",
}

TICKET_ID_RE = re.compile(r"INC-\d+")


def ticket_text(row):
    """Text to embed: category meaning + key fields (client name left out - it's noise)."""
    return (
        f"{row[3]}: {CATEGORY_HINTS.get(row[3], '')}. "
        f"Priority {row[2]}, handled by {row[4]}, via {row[6]}, status {row[7]}"
    )


def load_index(path=INDEX_PATH):
    # Only load an index you built yourself with rag_build.py: pickle runs code on load.
    with open(path, "rb") as f:
        data = pickle.load(f)
    return data["rows"], data["embeddings"]


def top_k(query_emb, embeddings, k=5):
    """Indices and scores of the k most similar rows, best first."""
    sims = cosine_similarity(query_emb, embeddings)[0]
    idx = np.argsort(sims)[-k:][::-1]
    return idx, sims


def majority(values):
    """Most common value and its count."""
    return Counter(values).most_common(1)[0]


def grounding_warnings(answer, top_ids, top_team):
    """Problems with an answer: citations outside the top k, no citations, unsupported team."""
    warnings = []
    cited = TICKET_ID_RE.findall(answer)
    bad = [c for c in cited if c not in top_ids]
    if bad:
        warnings.append(f"⚠️ Cited tickets not in top 5: {bad}")
    if not cited:
        warnings.append("⚠️ No ticket IDs cited - answer can't be traced to sources")
    if top_team.lower() not in answer.lower():
        warnings.append(f"⚠️ Answer's team not backed by retrieval (top 5 says {top_team})")
    return warnings
