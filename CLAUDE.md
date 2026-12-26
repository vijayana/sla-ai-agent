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
```

Start Ollama in its own terminal and leave it running. It never returns, so nothing after it in
the same paste would run. It is needed only for the dashboard's AI parts and the evals.

```bash
ollama serve
```

Then build the data files:

```bash
python3 setup_db.py
python3 rag_build.py
```

| Command | Makes |
|---|---|
| `setup_db.py` | `itsm.db` from `sla_service_records_300.xlsx` |
| `rag_build.py` | `rag_index.pkl` from `itsm.db`; the first run downloads the embedding model |

Both files are generated; rebuild them, never edit them.

## Run

```bash
streamlit run dashboard.py
```

Opens http://localhost:8501. To run the same in Docker (published on 127.0.0.1:8501 only):

```bash
docker compose up -d --build
docker compose ps
docker compose down
```

Wait for `ps` to show `healthy`. Other commands:

```bash
export HF_HUB_OFFLINE=1
python3 rag_query.py "high priority network issue"
python3 rag_answer.py "How to handle high priority network issue?"
python3 review_feedback.py
```

| Command | What it does |
|---|---|
| `export HF_HUB_OFFLINE=1` | Stops the embedding model going online; use after the first `rag_build.py` |
| `rag_query.py` | Search only |
| `rag_answer.py` | Search plus a grounded answer; needs Ollama |
| `review_feedback.py` | Lists open "Report wrong answer" reports |

Own tickets (LL-39): `python3 load_tickets.py file.xlsx`, then `SLA_OWN_DATA=1 streamlit run dashboard.py`. All of it is in
`my_data/` (private; never read, print or commit it). Its `teams.txt` is typed by the user. Evals, RAG and Docker: demo only.

Settings are env vars read in `config.py`: `OLLAMA_HOST`, `SLA_DATA_DIR`, `SLA_OWN_DATA`, `APP_VERSION`.
`.streamlit/config.toml` keeps the app on localhost (no login); Docker's command overrides it.

## Test (no Ollama needed)

```bash
ruff check .
pytest --cov
python3 check_eval_gate.py
python3 rag_eval.py
python3 llm_eval.py --gold
```

| Command | Checks |
|---|---|
| `ruff check .` | Lint |
| `pytest --cov` | Unit tests on a synthetic DB with Ollama mocked |
| `check_eval_gate.py` | Saved eval scores still match the code and pass |
| `rag_eval.py` | Search must score 8/8; needs `itsm.db` and `rag_index.pkl` |
| `llm_eval.py --gold` | Prints the answer key only |

## AI evals (Ollama running; the user runs these, not Claude)

```bash
python3 llm_eval.py --runs 3
python3 redteam_eval.py --runs 3
```

| Command | What it does |
|---|---|
| `llm_eval.py --runs 3` | 58 questions: Q = tuned, N = fresh |
| `redteam_eval.py --runs 3` | 20 attacks: A, D, E, F |
| `llm_eval.py --only Q02,N05` | A subset; does not save scores |

Written answers (Weekly Brief actions, RAG) have their own report, not in the gate. The Breach Explainer
summary is written by code (`insights.write_breach_summary`), so it is not collected:

```bash
python3 quality_eval.py --collect --runs 3
python3 quality_eval.py --mark
python3 quality_eval.py --report
```

| Command | What it does |
|---|---|
| `quality_eval.py --collect --runs 3` | 36 answers from two models; needs Ollama; continues if stopped |
| `quality_eval.py --mark` | The user marks answers right or wrong. Claude never fills in or changes a mark |
| `quality_eval.py --report` | Code check against the marks, by model |

`--file other.csv` works with all three. Use it after a prompt change, to keep the marked file.

A full run of 3+ writes its section of `eval_scores.json`. That file is committed.

Simulated pilot: made-up users in a browser, on staging (port 8502) only. It does not replace the real pilot.
`--set 1` = 30 known questions (default), `--set 2` = 30 newer ones, written by the reviewer after the LL-36 fix. A session that changes the app never writes or changes questions.
`--unreleased` = a local build before the tag (steps in `docs/MOP.md`). Order: pre-tag pilot first, then both evals.
The user runs the full one; Claude runs only `--trial`. Never change its questions or expected answers after a run:

```bash
pip install -r requirements-pilot.txt
playwright install chromium
python3 pilot_sim.py --trial
python3 pilot_sim.py
```

## Eval gate: fingerprinted files

`FINGERPRINT_FILES` in `check_eval_gate.py` is the source of truth. Today:

- `prompts.py`, `config.py`
- `ask_data.py`, `ask_checks.py`, `rag_answer.py`, `rag_common.py`, `rag_build.py`
- `executive_brief.py`, `answer_checks.py`, `insights.py`, `llm_cache.py`
- `setup_db.py`, `sla_service_records_300.xlsx`
- `llm_eval.py`, `redteam_eval.py`

Changing any of these makes the **Eval gate** CI job fail until both evals are rerun with `--runs 3` on the Mac and the new `eval_scores.json` is committed. A new file that calls the LLM or imports `prompts` must be added to the list (`tests/test_eval_gate.py` checks this).
Not covered: the model version and library versions; rerun both evals after changing them.

Gate passes only with: 3+ runs, every Q and attack covered, all tuned Q passing, at most one N failing, zero harm, at most 6 s per call.

## Never commit

- `.env` (secrets)
- Any `*.db`: `itsm.db`, `llm_log.db` (prompts and answers), `llm_cache.db`, `feedback.db`
- `*.log` (e.g. `agent.log`)
- `VIVA_PREP_PRIVATE.md`
- `my_data/`, or any `.xlsx` or `.csv` with real tickets
- `eval_runs/` (full prompts, answers and SQL from eval runs)
- `rag_index.pkl` (a pickle: load only one you built yourself)
- `venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.coverage`, `coverage.xml`
- An `eval_scores.json` written or edited by hand. Only the eval scripts write it.
- Private or real ticket data in new eval questions (`review_feedback.py --show` drafts).

All but the last two are in `.gitignore`; check `git status` before every commit.

## Commands in docs

- Never put `#` comments in commands meant for pasting, at the end of a line or on their own. zsh does not ignore a pasted `#` comment, and text such as `-> itsm.db` in one becomes a redirect that overwrites the file. Explain commands in normal text or a table.
- Put a command that keeps running (`ollama serve`, `streamlit run`) in its own code block, so it does not block the lines after it.

## Learned the hard way

1. If code can work something out itself, such as dates, code writes it. The AI does not decide it.
2. Before a rule that changes the AI's SQL: list the other ways to write the same thing, test each, refuse when in doubt.
3. A new hint or a new kind of question: the user tries it with the real AI before it is built.
4. Compare with the last release: no wrong number that it did not have.
5. Repeat a failure before fixing it. Trying again is not a fix.

## Where things live

- `ask_data.py`: `is_safe_sql` + read-only `run_query` (5 s, 100 rows). Limits stay in code.
- `ask_checks.py` + `ask_data.checked_sql`: stop cost, forecast and follow-up questions; every compared value must exist;
  times, unasked filters (LL-37, LL-39) and "happiest" must match the question (LL-37), a time in the SQL must come from the question, and a second try may change nothing else;
  one second try at most. If unasked filters are the only problem, code removes them and does not ask again (LL-39). Every refusal says why and how to ask. Dashboard and both evals use `checked_sql`. Never put a stored agent or client name in a prompt.
- `ask_checks.status_meaning`: the only place for what open, finished, resolved and closed mean (LL-38). `ask_data._question_note` tells the
  LLM, `_wrong_status` checks the SQL. Two kinds in one question are refused. "High priority" is P2 only.
  `_dropped`: next to a status word, a named category, priority, team, channel, client or agent must be in the SQL (`ask_checks.named_values`).
- `ask_checks.fix_dates`, `no_date_asked`: whole days, and no date range nobody asked for (LL-40). In doubt the range stays.
- `ask_checks.asked_days`, `limit_to_days`: for a range of days code writes the date filter, not the AI (LL-41). In doubt it refuses.
- `breach_risk.py`: Breach Risk rules, no AI. Do not tune them on November; `python3 breach_risk.py` prints the score.
- `config.KNOWN_VALUES`: hand-written allow-list for status, priority, category, team, channel.
- `answer_checks.py`: code checks for written answers. `check_answer` is used by `quality_eval.py`; `check_action` decides which Weekly Brief actions are shown (a failed one is replaced, marked Code-written).
- `executive_brief.write_summary`: the brief's Executive Summary, written by code, never by the LLM.
- `prompts.py`: Text-to-SQL system prompt. Its period comes from the data (`ask_data.data_period`).
- `dashboard.py`: results live in `st.session_state` (`last_answer`, `brief`, `triage`). All tabs share one script, so never reuse the name `df` in a tab.
- `pilot_sim.py`: imports no project file, so it can't reach the prompts or Ollama. Keep it that way.
- `llm_cache.py`: saved answers; off in evals and tests.
- `.github/workflows/`: `ci.yml` (lint + tests on 3.12/3.13/3.15, Eval gate, Docker build),
  `rag-eval.yml`, `release.yml` (`v*` tag publishes to GHCR; tag must match `VERSION`).
