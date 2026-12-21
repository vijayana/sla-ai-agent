"""Retrieval evaluation: does the top 5 for each test query point to the right category?

Exits non-zero if any query misses, so CI can run it.
"""
import sys

from rag_common import MODEL_NAME, load_index, majority, top_k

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


def main():
    from sentence_transformers import SentenceTransformer

    rows, emb = load_index()
    model = SentenceTransformer(MODEL_NAME)

    hits = 0
    for q, expected in TESTS.items():
        top, _ = top_k(model.encode([q]), emb)
        got, n = majority([rows[i][3] for i in top])
        ok = got == expected
        hits += ok
        print(f"{'✅' if ok else '❌'} {q!r} -> {got} ({n}/5)" + ("" if ok else f"  expected {expected}"))

    print(f"\nRetrieval accuracy: {hits}/{len(TESTS)}")
    return hits == len(TESTS)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
