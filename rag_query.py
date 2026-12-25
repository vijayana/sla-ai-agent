import sys

from config import DEMO_ONLY, OWN_DATA
from rag_common import MODEL_NAME, load_index, top_k


def main(query):
    from sentence_transformers import SentenceTransformer

    rows, embeddings = load_index()
    model = SentenceTransformer(MODEL_NAME)
    top_idx, sims = top_k(model.encode([query]), embeddings)
    print(f"\nQuery: {query}\nTop 5 similar tickets:")
    for i in top_idx:
        r = rows[i]
        print(f"  Score {sims[i]:.3f} | {r[0]} | {r[3]} | {r[1]} | {r[2]} | {r[4]} | {r[7]} | CSAT {r[8]}")


if __name__ == "__main__":
    if OWN_DATA:  # the search index holds the demo tickets
        print(DEMO_ONLY)
        sys.exit(2)
    main(sys.argv[1] if len(sys.argv) > 1 else "high priority network issue")
