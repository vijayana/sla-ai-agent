import pickle, sys
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

with open('rag_index.pkl', 'rb') as f:
    data = pickle.load(f)
rows, embeddings = data['rows'], data['embeddings']
model = SentenceTransformer('all-MiniLM-L6-v2')
query = sys.argv[1] if len(sys.argv) > 1 else "How to handle high priority network issue?"
q_emb = model.encode([query])
sims = cosine_similarity(q_emb, embeddings)[0]
top_idx = np.argsort(sims)[-5:][::-1]
context = ""
for i in top_idx:
    r = rows[i]
    context += f"- Ticket {r[0]}: {r[3]} for {r[1]}, Priority {r[2]}, Team {r[4]}, Channel {r[6]}, Status {r[7]}, CSAT {r[8]}\n"
print(f"\n=== QUERY ===\n{query}")
print(f"\n=== RETRIEVED CONTEXT (Top 5) ===\n{context}")
print(f"=== RAG ANSWER ===")
print(f"Based on {len(top_idx)} similar past tickets:")
print(context)
print(f"Recommendation: Route to team most common above, follow high-priority SLA, check CSAT patterns.")
