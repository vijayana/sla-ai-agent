import pickle
import sqlite3
import sys

from config import DEMO_ONLY, OWN_DATA
from rag_common import INDEX_PATH, MODEL_NAME, ticket_text


def main(db="itsm.db", out=INDEX_PATH):
    from sentence_transformers import SentenceTransformer

    con = sqlite3.connect(db)
    cur = con.cursor()
    cur.execute("SELECT ticket_id, client_account, priority, category, assigned_team, assigned_agent, channel, status, csat_score_1_5 FROM tickets")
    rows = cur.fetchall()
    con.close()
    print(f"Loaded {len(rows)} tickets")

    texts = [ticket_text(r) for r in rows]
    model = SentenceTransformer(MODEL_NAME)
    embeddings = model.encode(texts, show_progress_bar=True)

    with open(out, "wb") as f:
        pickle.dump({"rows": rows, "embeddings": embeddings}, f)

    print(f"Saved {out} - {embeddings.shape}")


if __name__ == "__main__":
    if OWN_DATA:  # the search index holds the demo tickets
        print(DEMO_ONLY)
        sys.exit(2)
    main()
