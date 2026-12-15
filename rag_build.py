import sqlite3, pickle
from sentence_transformers import SentenceTransformer

con = sqlite3.connect('itsm.db')
cur = con.cursor()
cur.execute("SELECT ticket_id, client_account, priority, category, assigned_team, assigned_agent, channel, status, csat_score_1_5 FROM tickets")
rows = cur.fetchall()
print(f"Loaded {len(rows)} tickets")

# Build text from structured fields - this is what we embed
texts = [f"{r[3]} ticket for {r[1]} priority {r[2]} assigned to {r[4]} team via {r[6]} status {r[7]}" for r in rows]

model = SentenceTransformer('all-MiniLM-L6-v2')
embeddings = model.encode(texts, show_progress_bar=True)

with open('rag_index.pkl', 'wb') as f:
    pickle.dump({'rows': rows, 'embeddings': embeddings}, f)

print(f"Saved rag_index.pkl - {embeddings.shape}")
