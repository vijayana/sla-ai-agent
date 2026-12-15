import sqlite3, pickle
from sentence_transformers import SentenceTransformer

con = sqlite3.connect('itsm.db')
cur = con.cursor()
cur.execute("SELECT ticket_id, client_account, priority, category, assigned_team, assigned_agent, channel, status, csat_score_1_5 FROM tickets")
rows = cur.fetchall()
print(f"Loaded {len(rows)} tickets")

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

# Build text from category meaning + key fields (client name left out - it's noise)
texts = [
    f"{r[3]}: {CATEGORY_HINTS.get(r[3], '')}. "
    f"Priority {r[2]}, handled by {r[4]}, via {r[6]}, status {r[7]}"
    for r in rows
]

model = SentenceTransformer('all-MiniLM-L6-v2')
embeddings = model.encode(texts, show_progress_bar=True)

with open('rag_index.pkl', 'wb') as f:
    pickle.dump({'rows': rows, 'embeddings': embeddings}, f)

print(f"Saved rag_index.pkl - {embeddings.shape}")
