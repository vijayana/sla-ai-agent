import pickle, sys
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
from collections import Counter
import numpy as np
import re, requests
from config import OLLAMA_URL, OLLAMA_MODEL

with open('rag_index.pkl', 'rb') as f:
    data = pickle.load(f)
rows, embeddings = data['rows'], data['embeddings']
model = SentenceTransformer('all-MiniLM-L6-v2')
query = sys.argv[1] if len(sys.argv) > 1 else "How to handle high priority network issue?"
q_emb = model.encode([query])
sims = cosine_similarity(q_emb, embeddings)[0]
top_idx = np.argsort(sims)[-5:][::-1]
context = ""
top_teams = []
for i in top_idx:
    r = rows[i]
    top_teams.append(r[4])
    context += f"- Ticket {r[0]}: {r[3]} for {r[1]}, Priority {r[2]}, Team {r[4]}, Channel {r[6]}, Status {r[7]}, CSAT {r[8]}\n"

top_team = Counter(top_teams).most_common(1)[0][0]
top_team_count = Counter(top_teams).most_common(1)[0][1]

print(f"\n=== QUERY ===\n{query}")
print(f"\n=== RETRIEVED CONTEXT (Top 5) ===\n{context}")




prompt = f"""You are an IT service desk assistant.
Use ONLY the 5 past tickets below. Do not invent teams, fixes or numbers.
Cite ticket IDs in brackets, e.g. [INC-20260012].
If the tickets don't answer the question, say so.

Question: {query}

Past tickets:
{context}
Answer in 2-3 short sentences: which team should handle it, and what pattern
the past tickets show (priority, status, CSAT)."""

try:
    r = requests.post(f"{OLLAMA_URL}/api/generate",
        json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False,
              "options": {"temperature": 0.2}}, timeout=60)
    answer = r.json()["response"].strip()
    source = "LLM (Qwen, grounded on top 5)"
except Exception:
    answer = f"Route to {top_team} team - it handled {top_team_count} of top 5 similar tickets."
    source = "Fallback (Ollama not reachable)"

print(f"=== RAG ANSWER [{source}] ===\n{answer}")

# Grounding check: every cited ticket must be one of the 5 retrieved
top_ids = {rows[i][0] for i in top_idx}
bad = [c for c in re.findall(r"INC-\d+", answer) if c not in top_ids]
print("⚠️ Cited tickets not in top 5:", bad) if bad else print("✅ All citations grounded")
# Extra checks: an answer with no sources, or a team the evidence doesn't support, is flagged
cited = re.findall(r"INC-\d+", answer)
if not cited:
    print("⚠️ No ticket IDs cited - answer can't be traced to sources")
if top_team.lower() not in answer.lower():
    print(f"⚠️ Answer's team not backed by retrieval (top 5 says {top_team})")
