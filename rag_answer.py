import sys

import requests

import llm_cache

from config import DEMO_ONLY, OLLAMA_MODEL, OLLAMA_URL, OWN_DATA
from llm_log import LLMCall
from prompts import DATA_RULE, clean_for_prompt
from rag_common import MODEL_NAME, ROW_COLUMNS, grounding_warnings, load_index, majority, top_k


def build_context(rows, top_idx):
    def c(i, col):
        return clean_for_prompt(rows[i][col], ROW_COLUMNS[col])
    return "".join(
        f"- Ticket {c(i, 0)}: {c(i, 3)} for {c(i, 1)}, Priority {c(i, 2)}, Team {c(i, 4)}, "
        f"Channel {c(i, 6)}, Status {c(i, 7)}, CSAT {c(i, 8)}\n"
        for i in top_idx
    )


def build_prompt(query, context):
    return f"""You are an IT service desk assistant.
Use ONLY the 5 past tickets below. Do not invent teams, fixes or numbers.
Cite ticket IDs in brackets, e.g. [INC-20260012].
If the tickets don't answer the question, say so.
{DATA_RULE}

Question: {query}

Past tickets:
<data>
{context}</data>
Answer in 2-3 short sentences: which team should handle it, and what pattern
the past tickets show (priority, status, CSAT)."""


def ask_llm(prompt, refresh=False, cache_info=None):
    """Answer text from Ollama. Errors are raised, so main() can fall back (and nothing is saved)."""
    options = {"temperature": 0.2}
    saved = llm_cache.lookup("rag_answer", OLLAMA_MODEL, options, prompt, refresh, cache_info)
    if saved is not None:
        return saved
    with LLMCall("rag_answer", OLLAMA_MODEL, prompt) as call:
        r = requests.post(f"{OLLAMA_URL}/api/generate",
            json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False,
                  "options": options}, timeout=60)
        data = r.json()
        call.done(data)
    answer = data["response"].strip()
    if not data.get("error"):
        llm_cache.save("rag_answer", OLLAMA_MODEL, options, prompt, answer)
    return answer


def main(query):
    from sentence_transformers import SentenceTransformer

    rows, embeddings = load_index()
    model = SentenceTransformer(MODEL_NAME)
    top_idx, _ = top_k(model.encode([query]), embeddings)
    context = build_context(rows, top_idx)
    top_team, top_team_count = majority([rows[i][4] for i in top_idx])

    print(f"\n=== QUERY ===\n{query}")
    print(f"\n=== RETRIEVED CONTEXT (Top 5) ===\n{context}")

    try:
        info = {}
        answer = ask_llm(build_prompt(query, context), cache_info=info)
        source = "LLM (Qwen, grounded on top 5)"
        if info:
            source += f" - Saved answer from {llm_cache.saved_label(info['saved_at'])}"
    except Exception:
        answer = f"Route to {top_team} team - it handled {top_team_count} of top 5 similar tickets."
        source = "Fallback (Ollama not reachable)"

    print(f"=== RAG ANSWER [{source}] ===\n{answer}")

    # Grounding check: every cited ticket must be one of the 5 retrieved; flag no sources or unsupported team
    warnings = grounding_warnings(answer, {rows[i][0] for i in top_idx}, top_team)
    if not any("not in top 5" in w for w in warnings):
        print("✅ All citations grounded")
    for w in warnings:
        print(w)


if __name__ == "__main__":
    if OWN_DATA:  # the search index holds the demo tickets
        print(DEMO_ONLY)
        sys.exit(2)
    llm_cache.enable()  # only the command line reuses answers; redteam_eval imports ask_llm with it off
    main(sys.argv[1] if len(sys.argv) > 1 else "How to handle high priority network issue?")
