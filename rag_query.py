import pickle, sys
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

with open('rag_index.pkl', 'rb') as f:
    data = pickle.load(f)
rows, embeddings = data['rows'], data['embeddings']
model = SentenceTransformer('all-MiniLM-L6-v2')
query = sys.argv[1] if len(sys.argv) > 1 else "high priority network issue"
q_emb = model.encode([query])
sims = cosine_similarity(q_emb, embeddings)[0]
top_idx = np.argsort(sims)[-5:][::-1]
print(f"\nQuery: {query}\nTop 5 similar tickets:")
for i in top_idx:
    r = rows[i]
    print(f"  Score {sims[i]:.3f} | {r[0]} | {r[3]} | {r[1]} | {r[2]} | {r[4]} | {r[7]} | CSAT {r[8]}")
