"""Retrieval evaluation: does the top 5 for each test query point to the right category?"""
import pickle
from collections import Counter
import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

TESTS = {
    "Customer cannot login, password reset fails": "Access & Permissions",
    "Invoice charged twice": "Billing & Account",
    "App crashes when saving": "Application Bug",
    "VM deployment failing in cloud": "Cloud Infrastructure",
    "Database query very slow": "Database & Storage",
    "Laptop will not turn on": "Hardware & Endpoint",
    "VPN keeps disconnecting": "Network & Connectivity",
    "User clicked a phishing link": "Security & Compliance",
}

d = pickle.load(open("rag_index.pkl", "rb"))
rows, emb = d["rows"], d["embeddings"]
model = SentenceTransformer("all-MiniLM-L6-v2")

hits = 0
for q, expected in TESTS.items():
    sims = cosine_similarity(model.encode([q]), emb)[0]
    top = np.argsort(sims)[-5:][::-1]
    cats = [rows[i][3] for i in top]
    got, n = Counter(cats).most_common(1)[0]
    ok = got == expected
    hits += ok
    print(f"{'✅' if ok else '❌'} {q!r} -> {got} ({n}/5)" + ("" if ok else f"  expected {expected}"))

print(f"\nRetrieval accuracy: {hits}/{len(TESTS)}")
