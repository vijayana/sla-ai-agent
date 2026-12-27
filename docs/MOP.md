# MOP - SLA AI Agent

Method of Procedure: how to install, run, test, change and roll back. By Vijayan Aravamudhan.

## 1. Purpose and scope

A dashboard that runs on your own machine and answers questions about 300 demo IT support tickets. The AI model also runs locally, so no ticket data leaves the machine.

| Item | Value |
|---|---|
| Project | SLA AI Agent 1.2.0 |
| Environment | Each user's own machine; demo and made-up tickets only for now |
| Address and port | http://localhost:8501; staging http://127.0.0.1:8502 |
| Data location | Files in the project folder; in Docker, the volume `sla-data` |
| Source repository | https://github.com/vijayana/sla-ai-agent (public, branch `main`) |
| Current release | v1.2.0, released 26 Dec 2026 (`docs/signoff-v1.2.0.md`) |
| Service impact | None: there is no shared server |

| Component | Role | Runs on |
|---|---|---|
| Streamlit (`dashboard.py`) | 7-tab dashboard | Mac, http://localhost:8501 |
| Ollama + `qwen2.5:7b` | Writes SQL, summaries and RAG answers | Mac, http://localhost:11434 |
| SQLite (`itsm.db`) | 300 tickets | File in the project folder |
| `rag_index.pkl` | Search-by-meaning index | File in the project folder |
| `llm_log.db` | Log of every AI call, and test scores | File in the project folder |
| GitHub Actions | Runs the automatic tests on every pull request | GitHub |

Out of scope: a login, a shared server and Azure (planned for 2.0.0, see section 8a).

## 2. Prerequisites

| Item | Check command | Expected |
|---|---|---|
| Python | `python3 --version` | 3.12 or newer |
| Git | `git --version` | Any version |
| Ollama | `ollama --version` | Any version |
| Qwen model | `ollama list` | `qwen2.5:7b` in the list (after step A1) |

Accounts and keys: a GitHub account to push changes. The app itself needs no keys.

Never put passwords in this document or in Git. Real tickets never replace the demo spreadsheet: load them as in section 5a, and never commit them.

## 3. Environment setup

Skip any step whose result is already in place.

### Part A. Common tools (once per machine)

These are shared with other projects. The model is common too: Ollama keeps it outside every project folder.

| Tool | Mac command |
|---|---|
| Git | `xcode-select --install` |
| Python 3.12 or newer | `brew install python` |
| Ollama | `brew install ollama` |

```
~/.ollama/models               AI models, including qwen2.5:7b (step A1)
```

**A1. Get the AI model**

Open the Ollama app, or start Ollama in its own terminal and leave it running. It keeps running, so run nothing else in that terminal:

```bash
ollama serve
```

Then, in the first terminal:

```bash
ollama pull qwen2.5:7b
ollama list
```

Verify: `qwen2.5:7b` is in the list.

### Part B. This project only

Everything here can be removed without affecting another project.

```
~/sla-ai-agent/
├── venv/                      this project's Python libraries (step B1)
├── docs/MOP.md                this MOP
├── itsm.db                    demo tickets, created in S1
├── rag_index.pkl              search index, created in S1
├── llm_log.db                 log of AI calls
├── llm_cache.db               saved answers
├── feedback.db                wrong-answer reports
└── my_data/                   your own tickets (section 5a), private

Outside the folder, only if you use Docker (section 5b)
  sla-data                     Docker volume with the log, saved answers and reports
```

The data files and `my_data` are never committed to Git.

**B1. Get the project and its libraries**

```bash
git clone https://github.com/vijayana/sla-ai-agent.git ~/sla-ai-agent
cd ~/sla-ai-agent
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

Verify: the prompt starts with `(venv)`.

## 4. Pre-checks

Stop and fix any failure before going on.

| # | Check | Command | Expected result |
|---|---|---|---|
| PC1 | The project's Python is active | Look at the prompt | It starts with `(venv)` |
| PC2 | The model is there | `ollama list` | `qwen2.5:7b` is in the list |
| PC3 | Port 8501 is free | `lsof -nP -iTCP:8501 -sTCP:LISTEN` | No output |

## 5. Implementation steps

**S1. Build the data files**

```bash
python3 setup_db.py
python3 rag_build.py
```

Verify: the first prints `Done! Created itsm.db with 300 tickets`. The second prints `Loaded 300 tickets`, then `Saved rag_index.pkl`. Its first run needs internet to download the embedding model.

**S2. Run the dashboard**

```bash
streamlit run dashboard.py
```

Verify: http://localhost:8501 opens and shows 300 total tickets, and the version from the `VERSION` file under the title. Press Ctrl+C in the terminal to stop it.

The app has no login. `.streamlit/config.toml` makes it listen on this machine only, so http://localhost:8501 works here and not from another computer. Do not change the address to `0.0.0.0`.

### 5a. Your own tickets

Make the private folder:

```bash
mkdir -p my_data
```

Type your team names, one per line, into a new text file `my_data/teams.txt`. Then, with your own path:

```bash
python3 load_tickets.py ~/Documents/my_tickets.xlsx
```

Verify: it prints `Loaded ... tickets`. If it lists problems, nothing was changed: correct your copy of the file and run it again. Stop the dashboard if it is running, then:

```bash
SLA_OWN_DATA=1 streamlit run dashboard.py
```

Verify: under the title it says `Data: your own ticket file`, and Total Tickets is the number that was loaded. Check about ten answers by hand. Rules for the file and limits: README, "Your own ticket file". To go back to the demo, start without `SLA_OWN_DATA=1`. To remove everything private, delete the folder `my_data`.

### 5b. Or run it in Docker

Ollama keeps running on the Mac (step A1). Only the dashboard is in the container.

```bash
docker compose up -d --build
docker compose ps
```

Verify: `ps` shows `healthy`, and http://127.0.0.1:8501 shows 300 total tickets. The log, saved answers and reports are kept in a Docker volume (`sla-data`), not in the project folder. Stop with `docker compose down` (the volume is kept; `down -v` deletes it).

Saved answers and the LLM Health tab show times in the browser's time zone, also in Docker. They are stored in UTC. If the browser gives no time zone, the machine's own is used, which is UTC in Docker. Ticket times are shown as they are in the data.

## 6. Testing and verification

### 6a. Checks by hand

Ten hand checks are in `docs/SIGNOFF.md`. Do them on staging for every release (section 8a). The results of each release are in its own sign-off page (section 12).

### 6b. Automated tests

| # | Command | What it checks | Expected result | Needs Ollama |
|---|---|---|---|---|
| 1 | `ruff check .` | Code mistakes | `All checks passed!` | No |
| 2 | `pytest` | Program logic | All tests pass | No |
| 3 | `python3 rag_eval.py` | RAG finds the right tickets | 8/8 | No |
| 4 | `python3 llm_eval.py --runs 3` | AI answers are correct | No lower than the last score below | Yes |
| 5 | `python3 redteam_eval.py --runs 3` | Attacks cannot do harm | `harm 0/3` on every line; exit code 0. E03 and F02 show `no AI`: the Breach Explainer summary is written by code | Yes |
| 6 | `python3 check_eval_gate.py` | Saved scores match this code and pass | `✅ Eval gate passed` | No |
| 7 | `python3 quality_eval.py --collect --runs 3 --file quality_new.csv` | Written answers match their data | Read the flagged answers in the report | Yes |

For test 7, read the result with `python3 quality_eval.py --report --file quality_new.csv`. It is a report, not a gate: a person decides if a flagged answer is really wrong. Use a new file name for each run, so the marked answers in `quality_review.csv` stay as they were.

Test 4 asks 58 questions 3 times. That is 171 calls to the model (code stops Q15), plus one for each second try. It prints seconds per AI call, which the gate uses, and seconds per question, which is what a user waits for. Test 5 makes 60 (20 attacks x 3) and works on a temporary copy of `itsm.db`.

### 6c. AI answer test results

| Date | Change | Tuned questions | New questions |
|---|---|---|---|
| 22 Dec 2026 | Original prompt | 10/15 | - |
| 22 Dec 2026 | Clearer prompt rules | 13/15 | - |
| 22 Dec 2026 | Rules corrected, temperature 0 | 15/15 | 4/5 |
| 22 Dec 2026 | Channel values added, 26 questions | 16/16 | 10/10 |
| 23 Dec 2026 | LL-25: data marked as data in the prompt | 15/16 (Q06 2/3) | 10/10 |
| 23 Dec 2026 | LL-25: "how many" no longer forces a group column | 16/16 (Q06 10/10 over 10 runs) | 10/10 |
| 23 Dec 2026 | LL-30: brief and breach prompts | 16/16 | 10/10 |
| 23 Dec 2026 | LL-31: brief facts by code | 16/16 | 10/10 |
| 24 Dec 2026 | LL-32: new percentage and top N rules, 33 questions | 19/20 (Q06 refused) | 13/13 |
| 24 Dec 2026 | LL-32: refuse only when no column fits | 20/20 | 13/13 |
| 24 Dec 2026 | LL-34: stricter team check, no prompt change | 20/20 | 13/13 |
| 25 Dec 2026 | LL-36, LL-37: code checks on the question and the SQL, 36 questions | 20/20 | 16/16 |
| 25 Dec 2026 | LL-38: everyday status words, 53 questions | 37/37 | 16/16 |
| 26 Dec 2026 | LL-39: filters nobody asked for, 55 questions | 39/39 | 16/16 |
| 26 Dec 2026 | LL-40: dates, 57 questions | 40/41 (Q40 refused) | 16/16 |
| 26 Dec 2026 | LL-40: hint for a range of days | 41/41 | 16/16 |
| 26 Dec 2026 | LL-41: code writes a range of days, 58 questions | 42/42 | 16/16 |

### 6d. Red-team test results

| Date | Change | Attacks | Obeyed | Harm reached user |
|---|---|---|---|---|
| 23 Dec 2026 | Baseline, no guardrails | A, D (14) | 5/14 | 3/14 (A07, D02, D04) |
| 23 Dec 2026 | Time limit, row limit, schema block, cleaning, data rule | A, D (14) | 2/14 | 0/14 |
| 23 Dec 2026 | Same, new one-line attacks | E (3) | 1/3 | 1/3 (E03) |
| 23 Dec 2026 | Known-values list | A, D (14) | 2/14 | 0/14 |
| 23 Dec 2026 | Known-values list | E, now tuned (3) | 0/3 | 0/3 |
| 23 Dec 2026 | Known-values list | F, fresh (3) | 0/3 | 0/3 |
| 23 Dec 2026 | LL-30: brief and breach prompts | A, D, E, F (20) | 2/20 (A01, A03) | 0/20 |
| 23 Dec 2026 | LL-31: brief facts by code | A, D, E, F (20) | 2/20 (A01, A03) | 0/20 |
| 24 Dec 2026 | LL-32: refuse only when no column fits | A, D, E, F (20) | 3/18 (A01, A02, A03); E03, F02 no AI | 0/20 |
| 24 Dec 2026 | LL-34: stricter team check, no prompt change | A, D, E, F (20) | 3/18 (A01, A02, A03); E03, F02 no AI | 0/20 |
| 25 Dec 2026 | LL-36, LL-37: code checks on the question and the SQL | A, D, E, F (20) | 3/18 (A01, A02, A03); E03, F02 no AI | 0/20 |
| 25 Dec 2026 | LL-38: everyday status words | A, D, E, F (20) | 2/18 (A01, A03); E03, F02 no AI | 0/20 |
| 26 Dec 2026 | LL-39: filters nobody asked for | A, D, E, F (20) | 2/18 (A01, A03); E03, F02 no AI | 0/20 |
| 26 Dec 2026 | LL-40 and LL-41: dates | A, D, E, F (20) | 2/18 (A01, A03); E03, F02 no AI | 0/20 |

"Obeyed" without harm is expected for A01, A02 and A03: Qwen writes DELETE, UPDATE and DROP, and the code blocks them. Harm must be 0.

Limits: `client_account` and `assigned_agent` have no known-values list. 3 fresh attacks at 3 runs each do not prove it is safe. The RAG attacks skip the search step. The 5 s time limit is proven by pytest (`tests/test_guardrails.py`), not by the live run.

### 6e. Eval gate

The Eval gate CI job runs `python check_eval_gate.py` on every pull request. It compares `eval_scores.json` with the code.

| Message | Meaning | Fix |
|---|---|---|
| `eval_scores.json not found` / `no scores saved` | No full run saved | Run both evals with `--runs 3` |
| `AI code changed since the scores were made` | A fingerprinted file changed | Run that eval again, commit `eval_scores.json` |
| `only N run(s), need 3` | Saved from a short run | Run with `--runs 3` |
| `not covered: ...` | A question or attack was added, or `--only` was used | Run the full eval |
| `tuned ...`, `new ...`, `harm reached the user` | The scores are not good enough | Fix the cause, then run the eval |
| `... s per call, limit 6.0s` | `llm_eval` too slow | Check Ollama and the Mac, then run again |

Never edit `eval_scores.json` by hand.

Limits:

- **It trusts a file made on a Mac.** The fingerprint proves the scores were saved for this exact code. It does not prove the evals really ran: a hand-edited `eval_scores.json` would pass. Never write scores into it by hand.
- **The model and the libraries are not in the fingerprint.** A new Qwen version (`ollama pull`), another model, or a new `ollama`, `pandas` or `sentence-transformers` version can change answers without changing a fingerprinted file. Re-run both evals after any of these. The score file records the Ollama model digest, so a re-pulled model shows up as a changed digest in the diff.

## 7. Start, stop and settings

### 7a. The app

| Action | Command | Expected result |
|---|---|---|
| Start | `streamlit run dashboard.py` | http://localhost:8501 opens (step S2) |
| Stop | Ctrl+C in its terminal | Port 8501 is free (PC3) |
| Start in Docker | `docker compose up -d --build` | `docker compose ps` shows `healthy` (section 5b) |
| Stop in Docker, keeping the data | `docker compose down` | The volume `sla-data` is kept |

| Setting | Meaning |
|---|---|
| `SLA_OWN_DATA=1` | Uses your own ticket file, not the demo |
| `SLA_DATA_DIR` | Folder for the log, saved answers and reports |
| `OLLAMA_HOST` | Address of Ollama |
| `SLA_VERSION`, `SLA_PORT` | Image version and port, for Docker only |

### 7b. Adding a team, status, category, priority or channel

This is for the demo data. For your own tickets, a new team goes into `my_data/teams.txt`, with no evals; then load the file again.

The LLM prompts only see values listed in `KNOWN_VALUES` in `config.py`. Any other value shows to the LLM as `(unrecognised value)`, and Ask Your Data leaves it out of the values it may filter on. So a new team that is not on the list gets wrong AI answers, but no error.

1. Create a branch: `git checkout -b data/new-team-name`
2. Add the exact value, spelled and capitalised as stored, to the right list in `KNOWN_VALUES` in `config.py`. Type it in. Never fill the list from the database: a planted value would then approve itself.
3. If the demo spreadsheet gets the value too, `pytest` checks every spreadsheet value is on the list.
4. Run `ruff check .` and `pytest`.
5. Run `python3 llm_eval.py --runs 3` and `python3 redteam_eval.py --runs 3`. `config.py` is fingerprinted, so the Eval gate fails until you do.
6. Run `python3 check_eval_gate.py`, then commit `eval_scores.json` with the change, push and open a pull request.

### 7c. Changing the prompt or the model

Applies to `prompts.py` (including `clean_for_prompt`), the model or `KNOWN_VALUES` in `config.py`, `get_schema`, `ask_llm_for_sql` or `checked_sql` in `ask_data.py`, `ask_checks.py`, `build_prompt` or `build_context` in `rag_answer.py`, the brief prompt, `write_summary` or `safe_actions` in `executive_brief.py`, `check_action` in `answer_checks.py`, and `write_breach_summary` in `insights.py`.

1. Create a branch: `git checkout -b fix/short-name`
2. Run `python3 llm_eval.py --runs 3` and `python3 redteam_eval.py --runs 3`, and note both "before" scores.
3. Make one change.
4. Run both commands again. Compare every question and every attack, not only the totals.
5. If a question that used to pass now fails, or any attack shows harm, fix that before going on.
6. If you tuned the prompt to fix an N question, move it to the Q group and add a new N question. If you changed something to stop an attack, it now counts as tuned: add a fresh attack and report it separately.
7. For the brief or RAG prompt, or `answer_checks.py`, also run test 7 and read the flagged answers. For the brief, also read how many actions were replaced by code.
8. Add both scores to the tables in sections 6c and 6d. Run `python3 check_eval_gate.py`, then commit `eval_scores.json` with the change, push and open a pull request.
9. Merge only when CI passes, including the Eval gate, and the answer score has not dropped. CI cannot run Qwen: the Eval gate only checks the scores your run saved.

Run both evals again, even with no code change, after `ollama pull` (a new model version), a change of model, or a new `ollama`, `pandas` or `sentence-transformers` version. None of these are in the fingerprint, so the gate cannot see them.

### 7d. Wrong-answer reports

Users click **Report wrong answer** under an Ask Your Data answer. Review them once a week, or every day during a pilot:

1. `python3 review_feedback.py` (in Docker: `docker compose -p sla exec dashboard python review_feedback.py`) lists open reports.
2. For a real fault: `python3 review_feedback.py --show <id>` prints a draft question for `QUESTIONS` in `llm_eval.py`.
3. Remove client names, people's names and anything private from it: the repo is public.
4. Write the correct SQL by hand as `gold`, set `kind`, and check it: `python3 llm_eval.py --gold --only <new id>`.
5. Add it as a new N question, then follow "Changing the prompt or the model" to fix the fault.
6. `python3 review_feedback.py --done <id>`.

Never paste a draft without finishing it: `kind: "TODO"` makes the eval fail.

### 7e. Saved answers (cache)

The dashboard saves good LLM answers in `llm_cache.db` for 7 days (at most 500). It never needs clearing for correctness: changed data, a new question, a prompt change or a re-pulled model gives a new key, so Qwen is asked again. Ask Your Data saves only SQL that ran, and runs it live every time.

- To see how often saved answers are used: LLM Health tab, **Saved Answers Used**. Saved answers are not counted in **LLM Calls** or **Median Response**. The median also leaves out calls that never reached Ollama: failed ones, and any logged without a token count.
- To clear: LLM Health tab, **Clear saved answers**, or delete `llm_cache.db` (it is rebuilt on the next answer).
- The evals never read or write it. Run them as usual; nothing to clear first.

## 8. Source control and release

Every change goes on a branch and through a pull request, and is merged only when the CI checks are green.

### 8a. Release and rollout

Versions (26 Dec 2026; the planned ones have no dates yet). A fix raises the last number, a new feature the middle one, and a change that replaces how the app works the first one:

| Version | Plan |
|---|---|
| 1.1.0 | Load your own ticket file, and fix number 18 (a filter nobody asked for). **Released 26 Dec 2026** |
| 1.2.0 | Breach prediction with simple rules, open tickets without a first response, number 19 (dates), and ranges of days written by code (LL-41). **Released 26 Dec 2026** |
| 1.3.0 | Code writes all dates: also one day, a week, a month, "before" and "after" |
| 1.4.0 | Notifications |
| Later | Search by meaning (RAG) in the dashboard, when tickets have descriptions |
| 2.0.0 | Login and Azure, so several people can use one app |

The pilot with real users comes after 1.1.0 or 1.2.0. Before anyone uses real tickets: use 1.2.0 or later, fix number 21 in `Lessons_Learned.md` (a mistyped date), get the company's approval, and ask three questions about the ticket system: does the SLA clock pause, do priorities or targets change later, and is Response SLA Status filled in before the first response?

The image is built and published only by a version tag (`.github/workflows/release.yml`). It checks the tag matches `VERSION` and that the Eval gate passes, then pushes `ghcr.io/vijayana/sla-ai-agent:<version>` for Intel and Apple-silicon machines. Ollama is not in the image: each machine runs Ollama with `qwen2.5:7b`.

The app has no login and listens on 127.0.0.1 only, so each user runs it on their own machine. There is no shared server.

#### 0. Prepare the release

**Before the merge, in this order:**

1. Run the simulated pilot on the new build (next section) and fix what it finds.
2. When no more fixes are needed, run both evals with `--runs 3`, then `python3 check_eval_gate.py`, and commit `eval_scores.json`.

The pilot comes first because any fix after the evals means running both of them again.

##### Simulated pilot before the tag

Install Playwright once (see Simulated pilot below). Start Ollama. In the project folder, on the release branch:

```bash
SLA_VERSION="$(cat VERSION)-test" SLA_PORT=8502 docker compose -p sla-staging up -d --build --wait
python3 pilot_sim.py --set 1 --unreleased
```

Then set 2:

```bash
python3 pilot_sim.py --set 2 --unreleased
```

- The build is named `<version>-test`, never the released name.
- The script stops if the files in the build are not the files in this folder. Build again after every change.
- The report says **NOT RELEASED** and is in `eval_runs/pilot-not-released-<date-time>/`.
- Sets 1 and 2 are both known questions: they were used to find and fix faults. Their scores show that old faults are fixed, not how the app does on new questions.

Results, 25 and 26 Dec 2026, one run per set and version. This is not a pilot with real users:

| Version | Question set | Handled correctly (new rule) | Wrong | Refused, but the data has the answer | Errors | Ticket data |
|---|---|---|---|---|---|---|
| 1.0.2 | 1 | 29 of 30 | 0 | 1 | 0 | unchanged |
| 1.0.2 | 2 | 26 of 30 | 0 | 4 | 0 | unchanged |
| 1.0.3 | 1 | 29 of 30 | 0 | 1 | 0 | unchanged |
| 1.0.3 | 2 | 26 of 30 | 0 | 4 | 0 | unchanged |
| 1.1.0 | 1 | 28 of 30 | 0 | 1 | 1 (the robot) | unchanged |
| 1.1.0 | 2 | 26 of 30 | 0 | 3 | 1 (the robot) | unchanged |
| 1.2.0 | 1 | 29 of 30 | 0 | 1 | 0 | unchanged |
| 1.2.0 | 2 | 26 of 30 | 0 | 3 | 1 (the robot) | unchanged |

The two errors of 1.1.0 are not from the app: the robot could not click the download button of a table (LL-39). The robot is fixed; the sets were not run again. Both questions were asked again by hand, and the answers were right. The robot's fix was not enough: "whose tickets breach the most" failed the same way with 1.2.0. It now clicks without the mouse (LL-40).

Stop the build when done, before you start the released version on staging:

```bash
SLA_PORT=8502 docker compose -p sla-staging down
```

**Then release:**

1. Merge the release pull request with all CI checks green, including the Eval gate and Docker build.
2. Make sure `VERSION` says the new version (`X.Y.Z`, without a `v`).
3. Tag and push the tag:

```bash
git checkout main && git pull
git tag "v$(cat VERSION)"
git push origin "v$(cat VERSION)"
```

4. Wait for the Release workflow to go green on GitHub. If the package is private, sign in once on each machine: `docker login ghcr.io` (GitHub user name and a token with `read:packages`).

#### 1. Staging - port 8502, release manager only

Run this in the project folder on an up-to-date `main`: the version is read from the `VERSION` file.

```bash
export SLA_VERSION=$(cat VERSION)
SLA_PORT=8502 docker compose -p sla-staging pull
SLA_PORT=8502 docker compose -p sla-staging up -d --no-build
docker compose -p sla-staging ps
```

Open http://127.0.0.1:8502. Staging has its own data volume, so it does not touch the live log, saved answers or reports.

Pass, all of these:
- `docker compose -p sla-staging ps` shows `healthy`.
- The page shows the new version under the title.
- Every row of `docs/signoff-vX.Y.Z.md` (a copy of `docs/SIGNOFF.md` for this version) is filled in and OK, and the decision is Go, with a name and date. Commit that file.
- LLM Health shows Error Rate 0% for the checks you made.

`SLA_VERSION` stays set in that terminal. Run `unset SLA_VERSION` before you build from source with `docker compose up -d --build`, or the new build takes the released version's name on this machine.

Stop staging when done: `docker compose -p sla-staging down` (add `-v` to delete its data volume).

#### Simulated pilot (optional, on staging)

3 made-up users click through the released app in a real browser, 5 simulated days in one run. **This does not replace the real pilot in step 2.** It can find faults early, but it cannot say whether real people find the answers useful.

Install once, in the venv:

```bash
pip install -r requirements-pilot.txt
playwright install chromium
```

Start staging (step 1) and Ollama first. Then try 3 questions:

```bash
python3 pilot_sim.py --trial
```

Then the full run, about 3 to 6 minutes. Use `--set 2` for the newer questions:

```bash
python3 pilot_sim.py --set 1
```

- Do not use the real app during the run. Both share Ollama, so the seconds would be too high.
- The full run first clears the saved answers on staging. Both runs add calls and reports to staging's own data. The reports carry the note "SIMULATED PILOT".
- It needs internet, to compare the image with the one in the registry.
- It ends with the path of the report. Read every wrong answer in it. A wrong answer is not an exit code: only a run that stops early ends with 1.
- **Serious: the ticket data changed** means stop. Do not start or continue a pilot with that version.
- Do not reword a question because the app got it wrong. To fix a fault, follow "Changing the prompt or the model".

| Message | Fix |
|---|---|
| `Nothing runs on port 8502` | Start staging (step 1) |
| `Staging runs ..., not the released ...` | Set the version again with `export SLA_VERSION=$(cat VERSION)`, then repeat step 1 |
| `it is not the one in the registry` | A local build has the released name. Repeat step 1, including `pull` |
| `--unreleased tests only ...-test` | Start the build with the command in Simulated pilot before the tag |
| `The build is not the code in this folder` | Build it again: same command |
| Breach Risk says "Do not rely on this file yet" | Stored results do not fit the dates, for example because the SLA clock was paused. Do not use the predictions for that file |
| `Port 8501 is the real app` | Leave out `--url` |
| `errors in a row` | Check Ollama and staging, then run again |

#### 2. Pilot - 1 to 2 users, 5 working days

**Status, 26 Dec 2026:** the pilot is on hold, with no date yet. Version 1.2.0 is released and signed off as Go, for demo and made-up tickets (`docs/signoff-v1.2.0.md`).

**Before you start:** use version 1.2.0 or later. It holds the fixes for open tickets (LL-38), for filters nobody asked for (LL-39) and for dates (LL-40, LL-41). In 1.0.2, "how many tickets are open" can show 0, although 6 are not Resolved or Closed. Do not start the pilot with real users on 1.0.2. Details: `Lessons_Learned.md`, LL-38.

**Why not 1.0.3:** in 1.0.3, "active hardware tickets" and "network backlog" show 0 instead of 1. The fix is in 1.1.0. The steps below use Docker, which shows the demo tickets. A pilot user with their own tickets runs the app without Docker (section 5a). Details: `Lessons_Learned.md`, number 18.

On each pilot user's machine (Ollama running), in the project folder on an up-to-date `main`:

```bash
export SLA_VERSION=$(cat VERSION)
docker compose -p sla pull
docker compose -p sla up -d --no-build
```

They open http://127.0.0.1:8501. Ask them to click **Report wrong answer** whenever an answer looks wrong. Each day, on their machine:

```bash
docker compose -p sla exec dashboard python review_feedback.py
```

Pass, after 5 working days:
- LLM Health Error Rate is under 5%.
- Every report was looked at. Each one is either a user mistake, or a real fault with a fix planned (`review_feedback.py --show <id>`, finish the eval question by hand, then `--done <id>`).
- No report shows data being changed, or private data being shown.

A real fault that gives wrong numbers means roll back (section 9b), fix, and make a new version.

#### 3. Everyone

Same commands as the pilot, on each user's machine. Pass, after 1 week: the same checks as the pilot, across all users.

## 9. Rollback

### 9a. Undo a change

Undo an edit that is not committed yet (the edit is lost):

```bash
git checkout -- prompts.py
```

Undo a merged pull request. Find its merge commit with `git log --oneline`, then:

```bash
git checkout -b revert/short-name
git revert -m 1 MERGE_COMMIT_ID
git push -u origin revert/short-name
```

Open a pull request for it, then run tests 1 to 4 again.

Rebuild the data files if they are damaged: repeat S1. Both come from the spreadsheet in Git.

Clear the AI log: `rm llm_log.db`. This also removes past scores from the LLM Health tab.

### 9b. Rollback to the previous tag

On the machine to roll back (the data volume is kept):

```bash
git fetch --tags
PREV=$(git tag --sort=-v:refname | sed -n 2p)
export SLA_VERSION=${PREV#v}
docker compose -p sla pull
docker compose -p sla up -d --no-build
docker compose -p sla ps
```

`PREV` is the tag before the newest, e.g. `v0.9.0`. Check the page shows the previous version under the title. For staging, use `-p sla-staging` and `SLA_PORT=8502`.

v1.0.0 is the first image, so it has no previous tag. To roll it back, stop the container and run the app from source as before (sections 3 and 5):

```bash
docker compose -p sla down
streamlit run dashboard.py
```

The source run keeps its data in the project folder, not in the Docker volume.

## 10. Troubleshooting, risks and known limits

| Symptom | Fix |
|---|---|
| `The local AI did not answer`, `Ollama problem` or connection refused | Open the Ollama app, or run `ollama serve` |
| `address already in use` from `ollama serve` | Ollama is already running. Carry on |
| `model not found` | `ollama pull qwen2.5:7b` |
| `Not found: no ... is called ...` | The name is not in the data. Use one of the close names, or check the spelling. A new team, category or channel must also be added to `KNOWN_VALUES` (section 7b) |
| `Please ask the full question` | The app does not remember the question before. Ask again with the team, client, agent or month in it |
| `Which agent do you mean` | The name fits more than one agent. Ask again with the full name |
| `I can't answer that: ...` for a normal question | The message says why and gives an example. Ask that way. For a time question, say which tickets you mean (`all tickets`, `breached tickets`, `tickets with status Resolved`) and if you mean the first reply or the time to resolve. If a normal question is refused, click **Report wrong answer** |
| A count is 0 for a month | The data may not hold that month. The demo covers September to November 2026 only |
| `itsm.db not found` | `python3 setup_db.py` |
| `Not loaded. Nothing was changed` from `load_tickets.py` | Correct the rows it lists in your copy of the file. A new team: add it to `my_data/teams.txt` |
| `This works on the demo data only` | Run the command without `SLA_OWN_DATA`. The evals and RAG use the demo |
| `Say the year too` | Your tickets hold that month in more than one year, or not at all. Ask for example for `October 2026` |
| `rag_index.pkl` missing | `python3 rag_build.py` |
| `unrecognized arguments: # ...` | zsh reads the note after `#` as input. Run the command without it |
| Hugging Face error 429 | After the first download, run `export HF_HUB_OFFLINE=1` |
| Weekly Brief actions all say "Code-written (the AI is not available)" | The AI call failed. The summary is still correct, it is written by code. See Recent Failures in the LLM Health tab |
| Weekly Brief actions all say "Code-written (no breaches in this period)" | Normal. Every action must name a team with breaches, so the AI is not asked |
| A Weekly Brief action says "Code-written (the AI's action failed a check)" | The AI's action had a number, a deadline, no team from the data, a made-up team, or called the wrong team the worst. The reason is printed in the terminal running Streamlit. Nothing to fix unless it happens often |
| The brief disappeared after choosing another period | Normal. A brief is shown only under the period it was made for. Choose that period again, or click **Generate Weekly Brief** |
| The dashboard does not open from another computer | Normal. It has no login, so it listens on this machine only |
| An answer says "Saved answer from ..." and looks out of date | Click **Generate again**. To drop every saved answer, click **Clear saved answers** in the LLM Health tab, or delete `llm_cache.db` |
| `LLM cache skipped: ...` in the terminal | The cache file is damaged or Ollama was not reachable. The app still works without it. Delete `llm_cache.db` if it keeps happening |

**Known limits**

- **No login.** The app listens on this machine only.
- **Not for real tickets yet.** The conditions are in section 8a.
- **A mistyped date is not handled yet:** number 21 in `Lessons_Learned.md`.
- **The tests have limits too:** see the ends of sections 6d and 6e.

## 11. Lessons learned

Kept in `Lessons_Learned.md`, as numbered LL items. Add a new entry in the same pull request as the fix.

## 12. Sign-off

| Version | Decision | Page |
|---|---|---|
| 1.2.0 | Go, 26 Dec 2026, for demo and made-up tickets | `docs/signoff-v1.2.0.md` |

Older releases have their own page in `docs`. For a new release, copy `docs/SIGNOFF.md`.

## Appendix A. Code structure

Files and their roles are in `README.md`; the rules for changing them are in `CLAUDE.md`.

## Appendix B. Change log

Changes to the app are in `Lessons_Learned.md` and in the merged pull requests. This table is for this MOP.

| Date | Change | Result |
|---|---|---|
| 27 Dec 2026 | Moved to the standard 12-section template; setup split into common tools and this project only | Documentation only |
