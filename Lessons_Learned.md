# 📝 Lessons Learned - SLA AI Agent

## LL-01: Small LLM Hallucinates Rankings

**Model:** Llama 3.2:1b  
**Question:** Which team is slowest?

| Attempt | AI Answer | Correct Answer |
| --- | --- | --- |
| 1 | SecOps | Cloud Ops 1487.1 mins ❌ |
| 2 | Eng Tier 2 | Cloud Ops 1487.1 mins ❌ |

**Lesson:** 1B model is too small for ranking / number tasks. It guesses.

---

## LL-02: Strict Prompts Backfire

**Prompt:** Strict RULES + ALL CAPS + "DO NOT HALLUCINATE"

**Result:** AI returned only `"5"` 😅

**Lesson:** Over-constraining makes small models panic and output less. Keep prompts simple.

---

## LL-03: Simple Prompt + Bigger Model = FIXED ✅

**Fix:**
- Model: Qwen 2.5:7b (instead of 1b)
- Prompt: Simple, friendly
- Temperature: 0.2

**Final Prompt That Worked (in `dashboard.py`):**

> You are a helpful SLA analyst.
> Here is the data: Slowest Category, Slowest Team, Slowest Agent, By Month, By Weekday, Breach by Category, Total Tickets, Breach Rate
> Question from user: {user_question}
> Please answer in 2-3 sentences using the numbers above, and give one helpful suggestion.

**Result:** Correct answer: **Cloud Ops 1487.1 mins** ✅

---

## LL-04: Recommendation For Next Project

1. Always test LLM with ranking questions first (e.g. "which is slowest?")
2. Start with simple prompt, add complexity only if needed
3. Use 7B+ model for production, 1B only for demo/speed
4. Set temperature low (0.2) for factual / number tasks
5. Validate LLM answer against chart values before trusting it

---

## LL-05: Validation Test Passed ✅

| Test | Question | AI Answer | Result |
| --- | --- | --- | --- |
| 1 | Which team needs more help? | Cloud Ops 1487.1 | ✅ Correct |
| 2 | Why is Saturday so slow? | Saturday 1928.5 | ✅ Correct |

**Lesson:** Always test AI Agent with 2-3 known answers before calling it "done". If it passes known tests, you can trust it on unknown questions.

---

## LL-06: CSAT Analysis - Slow = Unhappy ✅

**Action:** Added CSAT by Category / Team charts + added CSAT data to AI prompt.

**Test Question:** Does slow resolution cause low CSAT?

**Answer:** Correct - AI identified **Access & Permissions + Cloud Infrastructure** have both high resolution time AND low CSAT.

**Lesson:** AI Agent becomes more valuable when you give it TWO related datasets to correlate, not just one. Correlation = business insight.

---

## LL-07: Missing requirements.txt Breaks Sharing ❌ → ✅

**What Happened:** README said `pip install -r requirements.txt`, but file didn't exist. Friend couldn't run the project.

**Fix:**
1. Ran `pip freeze > requirements.txt` — got 43 messy packages
2. Cleaned it to only 9 needed packages: `streamlit, pandas, plotly, openpyxl, ollama, python-dotenv, requests, numpy, pillow`
3. Pushed: `git add requirements.txt && git commit -m "Add requirements.txt" && git push`

**Lesson:** Always test your own README setup steps on a fresh folder before sharing. If `pip install -r requirements.txt` doesn't work, your project isn't shareable yet.

---

## LL-08: Broken sla_agent.py Was Dead Code ❌ → ✅

**What Happened:** `sla_agent.py` on GitHub had README text, not code (1104 bytes). Thought app was broken. Backup file was already deleted.

**Check:** `dashboard.py` imports only `insights.py` + `llm_summary.py`, NOT `sla_agent.py`.

**Fix:** Deleted dead file: `git rm sla_agent.py`

**Lesson:** Before panicking about a broken file, check if anything actually imports it with `grep -n "sla_agent" dashboard.py`. Dead code should be deleted, not fixed.

---

## LL-09: Cleanup Dead Scheduler + Missing Dependency ❌ → ✅

**What Happened:** After deleting `sla_agent.py`, `run_agent.sh` + `plist` still tried to run it (would fail quietly). Also `setup_db.py` needed `sqlalchemy` but it wasn't in `requirements.txt`.

**Fix:**
1. Deleted scheduler: `git rm run_agent.sh com.vijayan.slaagent.plist`
2. Added missing dep: `echo "sqlalchemy==2.0.43" >> requirements.txt`
3. Checked README: `grep -i "email|alert" README.md` = empty, no false promise

**Lesson:** When you delete a file, always `grep` for anything that still references it. And always `grep "import"` to check if `requirements.txt` is complete.

## LL-10: Ask Your Data - Safe Text-to-SQL
- What: Added "Ask Your Data" tab - plain English -> SQL -> table + chart
- Files: prompts.py (NEW), ask_data.py (NEW), dashboard.py (tab 2)
- Safety: LLM only proposes SQL, validator blocks DROP/DELETE/INSERT, only SELECT, LIMIT 100, SQL always shown to user
- Bug 1: LLM used = 'breached' lowercase, real value is 'Breached' -> fixed with LOWER() LIKE '%breach%'
- Bug 2: LLM guessed year 2023, real data is 2026-09 to 2026-11 -> fixed with strftime('%m') + known values in prompt
- Bug 3: LLM did ORDER BY COUNT(*) but didn't SELECT it -> fixed with "MUST SELECT COUNT(*) AS count" rule
- Result: "Which team breached most in September?" -> IAM Support: 5 breaches


## LL-11: Breach Explainer
- Problem: Dashboard showed WHAT breached, not WHY
- Fix: Added explain_breach() in insights.py, dashboard.py imports it - ONE function only
- v2 Fix: Hardcoded targets 30 mins / 240 mins were WRONG. P4 target is 480 / 4320 mins. Fixed to use real columns response_sla_target_mins / resolution_sla_target_mins. Tested: INC-20260010 now correctly shows only Slow resolution, not Late first response.
- v3 Fix: Tab 3 missed 34 response-only breaches. Now breach = resolution OR response. Total 53 -> 87. No hardcoded targets - skip if missing. WHY signals computed live: Weekend, High-breach Team/Channel, Pending Vendor. Columns normalized once, so one function works for Excel + DB.
- Lesson: Column names differ - Excel uses 'Created At', DB uses 'created_at'. Fixed by normalizing columns once on load, not by duplicating functions.
- Result: New Tab 3 - Breach Explainer with Explanation column + Inspect one ticket, tested 87 breached


## LL-12: Weekly Executive Brief - NEW
Added 4th tab "Weekly Brief" in dashboard.py.
New file executive_brief.py: get_weekly_stats(), get_breach_breakdown(), generate_brief_narrative(), get_breached_tickets().
User picks Last 7 days / Last 30 days / All data -> Click Generate -> KPI cards + LLM narrative + Top 3 Actions + Breach table.
Note: Last 7 days shows "No tickets" because data is Sep-Nov 2026, not Dec. Use All data for demo.
Uses same Ollama + Qwen2.5:7b, same config.py. No data leaves machine.

## LL-13: OLLAMA_URL double /api/generate bug
Symptom: Weekly Brief showed fallback template summary, not real LLM summary.
Cause: config.py had OLLAMA_URL = "http://localhost:11434/api/generate"
But code did f"{OLLAMA_URL}/api/generate" -> called /api/generate/api/generate -> failed -> fallback used.
Fix: Keep OLLAMA_URL as BASE only: "http://localhost:11434"
Rule: Base URL in config.py, endpoint path in code - never both.
Lesson: If LLM shows fallback text, check URL first, not model. Also "bind: address already in use" means Ollama already running - that's good, not an error.


## LL-14: Auto-Triage - Rule-Based Triage + Real Teams
Added 5th tab "Auto-Triage (Rule-Based)". New file auto_triage.py.
Bug 1: Rule teams (Technical Support, IT Infrastructure, Customer Success) did not exist in data -> 7 of 8 real teams could never be predicted.
Fix 1: Data shows each category maps to exactly ONE team (100%). Team now comes from category -> 100% correct on all 300 tickets.
Bug 2: Substring matching -> "Download" matched "down", "SLA breach report" matched "breach" -> false P1.
Fix 2: Whole-word regex (\b...\b). Category name no longer used for priority.
Bug 3: Similar tickets sorted slowest first -> showed breached examples.
Fix 3: Only SLA-Met tickets, fastest first.
Also: phishing/malware -> P2, .DS_Store removed, .env + *.log restored to .gitignore.
Lesson: Check rules against REAL data values before trusting them. Label honestly - rule-based, not AI. Real RAG DONE Dec 15 - rag_build.py + rag_query.py + rag_answer.py working.

## LL-15: RAG recommendation must be computed, not fixed text
Bug: rag_answer.py first had a fixed recommendation line - same team every time, no matter what Top-5 said.
Fix: Count teams from actual Top-5 with Counter(top_teams), recommend most common team + count, e.g. Route to Field Services - it handled 3 of top 5 similar tickets.
Verified: Ran python rag_answer.py "laptop not working" - Top-5 had 3x Field Services, recommendation matched.
Also: Cleaned requirements.txt (removed duplicates, added sentence-transformers + scikit-learn) so fresh clone can run RAG.
Lesson: In RAG, Generate must use ONLY retrieved context. Fixed answer breaks grounding and trust, even if retrieval is correct.

### RAG - What I Learned (Dec 15)
- RAG = Retrieve first, then Generate. Without retrieval, LLM hallucinates.
- Embedding turns text into numbers. Similar meaning = similar numbers.
- Cosine similarity finds closest tickets, better than keyword search (it found "network issue" -> "Network & Connectivity" even with different words).
- Local model (all-MiniLM-L6-v2) is free, private, no data leaves MacBook.
- Challenge: HF Hub 429 rate limit. Fix: HF_HUB_OFFLINE=1 to use cached model.
- Challenge: DB had no title/description. Fix: Built text from structured fields (category + client + priority + team).
- Result: Query "high priority network issue" correctly retrieved 5x Infrastructure Team tickets.
- Next: Replace template answer with Ollama LLM using retrieved context as prompt.


## LL-16: Grounded is not the same as correct
Bug: Text built from labels only -> "cannot login" retrieved 4x Billing (matched "Customer"/"Account" words).
Hidden bug: Qwen still said IAM Support from its own knowledge, and citation check passed -> wrong evidence, right answer by luck.
Fix: Added plain-English CATEGORY_HINTS to embedded text, removed client name (noise). Rebuilt index.
Checks: Flag answers with no cited tickets, and answers whose team doesn't match the Top-5.
Eval: rag_eval.py - 8 test queries, one per category -> 8/8 (each 5/5). Before fix: login query 1/5.
Lesson: Measure retrieval, don't trust the LLM to cover for it. Grounding checks must test claims, not just IDs.

