import pickle

import numpy as np

from rag_common import CATEGORY_HINTS, grounding_warnings, load_index, majority, ticket_text, top_k

ROW = ("INC-1", "Acme", "P1 - Critical", "Network & Connectivity", "Infrastructure Team", "Ana", "Phone", "Resolved", 4.0)


def test_ticket_text_uses_hints_and_skips_client():
    text = ticket_text(ROW)
    assert text.startswith("Network & Connectivity: " + CATEGORY_HINTS["Network & Connectivity"])
    assert "handled by Infrastructure Team, via Phone, status Resolved" in text
    assert "Acme" not in text


def test_top_k_orders_by_similarity():
    emb = np.array([[1, 0], [0, 1], [0.9, 0.1], [0.5, 0.5]])
    idx, sims = top_k(np.array([[1, 0]]), emb, k=3)
    assert idx.tolist() == [0, 2, 3]
    assert sims[0] == 1.0


def test_load_index_roundtrip(tmp_path):
    p = tmp_path / "idx.pkl"
    with open(p, "wb") as f:
        pickle.dump({"rows": [ROW], "embeddings": np.zeros((1, 2))}, f)
    rows, emb = load_index(p)
    assert rows == [ROW] and emb.shape == (1, 2)


def test_majority():
    assert majority(["a", "b", "a"]) == ("a", 2)


def test_grounding_clean_answer():
    assert grounding_warnings("Route to Infrastructure Team [INC-1]", {"INC-1"}, "Infrastructure Team") == []


def test_grounding_flags_all_problems():
    w = grounding_warnings("Ask SecOps [INC-9]", {"INC-1"}, "Infrastructure Team")
    assert any("not in top 5: ['INC-9']" in x for x in w)
    assert any("team not backed" in x for x in w)
    w = grounding_warnings("Infrastructure Team handles it", {"INC-1"}, "Infrastructure Team")
    assert w == ["⚠️ No ticket IDs cited - answer can't be traced to sources"]
