# CLAUDE.md — SLA AI Agent

Streamlit SLA dashboard over `itsm.db` (300 demo tickets) with a local LLM (Qwen2.5:7b via
Ollama): safe Text-to-SQL, RAG, Weekly Brief, Auto-Triage. Full detail: `README.md`, `docs/MOP.md`.
The repo is public.

## Setup (Mac, Python 3.12+)

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
ollama pull qwen2.5:7b
ollama serve                 # own terminal; only needed for the dashboard's AI parts and the evals
python3 setup_db.py          # sla_service_records_300.xlsx -> itsm.db
python3 rag_build.py         # itsm.db -> rag_index.pkl (first run downloads the embedding model)
```

`itsm.db` and `rag_index.pkl` are generated; rebuild them, never edit them.

## Run

```bash
streamlit run dashboard.py                        # http://localhost:8501
docker compose up -d --build                      # same, in Docker, on 127.0.0.1:8501 only
docker compose ps                                 # wait for "healthy"
docker compose down
export HF_HUB_OFFLINE=1                           # after the first rag_build.py
python3 rag_query.py "high priority network issue"
python3 rag_answer.py "How to handle high priority network issue?"   # needs Ollama
python3 review_feedback.py                        # open "Report wrong answer" reports
```

Settings are env vars read in `config.py`: `OLLAMA_HOST`, `SLA_DATA_DIR`, `APP_VERSION`.

## Test (no Ollama needed)

```bash
ruff check .
pytest --cov                 # synthetic DB + mocked Ollama
python3 check_eval_gate.py   # eval gate: saved scores still match the code
python3 rag_eval.py          # retrieval, must be 8/8 (needs itsm.db + rag_index.pkl)
python3 llm_eval.py --gold   # print the answer key only
```

## AI evals (Ollama running; the user runs these, not Claude)

```bash
python3 llm_eval.py --runs 3          # 26 questions: Q = tuned, N = fresh
python3 redteam_eval.py --runs 3      # 20 attacks: A, D, E, F
python3 llm_eval.py --only Q02,N05    # a subset; does not save scores
```

A full run of 3+ writes its section of `eval_scores.json`. That file is committed.

## Eval gate: fingerprinted files

`FINGERPRINT_FILES` in `check_eval_gate.py` is the source of truth. Today:

- `prompts.py`, `config.py`
- `ask_data.py`, `rag_answer.py`, `rag_common.py`, `rag_build.py`
- `llm_summary.py`, `executive_brief.py`, `insights.py`, `llm_cache.py`
- `setup_db.py`, `sla_service_records_300.xlsx`
- `llm_eval.py`, `redteam_eval.py`

Changing any of these makes the **Eval gate** CI job fail until both evals are rerun with
`--runs 3` on the Mac and the new `eval_scores.json` is committed. A new file that calls the
LLM or imports `prompts` must be added to the list (`tests/test_eval_gate.py` checks this).
Not covered: the model version and library versions; rerun both evals after changing them.

Gate passes only with: 3+ runs, every Q and attack covered, all tuned Q passing, at most one
N failing, zero harm, at most 6 s per call.

## Never commit

- `.env` (secrets)
- Any `*.db`: `itsm.db`, `llm_log.db` (prompts and answers), `llm_cache.db`, `feedback.db`
- `*.log` (e.g. `agent.log`)
- `VIVA_PREP_PRIVATE.md`
- `eval_runs/` (full prompts, answers and SQL from eval runs)
- `rag_index.pkl` (a pickle: load only one you built yourself)
- `venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.coverage`, `coverage.xml`
- An `eval_scores.json` written or edited by hand. Only the eval scripts write it.
- Private or real ticket data in new eval questions (`review_feedback.py --show` drafts).

All but the last two are in `.gitignore`; check `git status` before every commit.

## Where things live

- `ask_data.py`: `is_safe_sql` + read-only `run_query` (5 s, 100 rows). Limits stay in code.
- `config.KNOWN_VALUES`: hand-written allow-list for status, priority, category, team, channel.
- `prompts.py`: Text-to-SQL system prompt.
- `llm_cache.py`: saved answers; off in evals and tests.
- `.github/workflows/`: `ci.yml` (lint + tests on 3.12/3.13/3.15, Eval gate, Docker build),
  `rag-eval.yml`, `release.yml` (`v*` tag publishes to GHCR; tag must match `VERSION`).
