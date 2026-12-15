# SLA AI Agent

AI-powered SLA dashboard with local-LLM insights and safe Text-to-SQL.

Ask your SLA data in plain English, see breaches, trends, and AI summaries — all running locally, no data leaves your machine.

![Dashboard](dashboard.png)

## Features

- 📊 Interactive Dashboard - SLA compliance, breaches by team / priority / category, avg resolution time, CSAT
- 💬 Ask Your Data - Ask in plain English, e.g. "Which team breached most in September?"
- 🧠 Local-LLM Insights - Qwen via Ollama summarizes breaches in plain English
- 🔍 Breach Explainer - Plain English why each ticket breached + ✨ Generate AI Summary button
- 📄 Weekly Executive Brief - One-page narrative + Top 3 Actions + Breach Breakdown tables (By Team / Priority / Category)
- 🤖 Auto-Triage + Resolution Suggester - Paste Title + Description, get Suggested Team + Priority + Resolution + Top 3 Similar Past Tickets
- 🔒 Safe Text-to-SQL - LLM only proposes SQL. Validator blocks DROP / DELETE / INSERT / UPDATE
- 📈 Plotly Charts - Interactive bar / pie charts

## Tech Stack

- Python 3.10+
- Streamlit - Dashboard
- Plotly - Charts
- Pandas + SQLAlchemy + SQLite (itsm.db) - Data
- Ollama + Qwen2.5:7b - Local LLM
- openpyxl - Excel import
## Project Structure

- dashboard.py - Streamlit dashboard (5 tabs)
- ask_data.py - Safe Text-to-SQL
- llm_summary.py - Helper to talk to Ollama, for Breach AI Summary
- config.py - ONE place for Ollama model name + URL
- insights.py - Breach Explainer logic: WHY signals
- executive_brief.py - Weekly Brief stats + narrative
- auto_triage.py - Auto-Triage: Team + Priority + Resolution Suggester
- prompts.py - System prompt for Text-to-SQL
- setup_db.py - Build itsm.db from Excel

## Data

- Source: sla_service_records_300.xlsx - 300 tickets
- DB: itsm.db, table tickets
- Date range: 2026-09-01 to 2026-11-29
- Key columns: ticket_id, client_account, priority, category
- assigned_team, assigned_agent, channel, status
- created_at, first_response_at, resolved_at
- resolution_sla_status - Met, Breached, At Risk
- actual_resolution_mins, csat_score_1_5
- Note: itsm.db and *.xlsx are in .gitignore. Demo data, not in GitHub. Run setup_db.py to rebuild DB.

## Setup

### Venv Commands (Mac) - By Vijayan Aravamudhan

```bash
python3 -m venv venv
source venv/bin/activate
deactivate
git clone https://github.com/vijayana/sla-ai-agent.git
cd sla-ai-agent
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:7b
ollama serve
python3 setup_db.py
streamlit run dashboard.pyHow to Use Auto-TriageGo to Auto-Triage tabEnter Title, e.g. Payment failedEnter Description, e.g. Customer payment deducted but invoice still unpaidSelect Category, e.g. Billing & AccountClick Triage This TicketYou get: Suggested Team, Suggested Priority + Reason, Suggested Resolution, Top 3 Similar Past Tickets + Avg Resolution TimeExample: Payment failed -> Customer Operations / P1 - Critical (keyword: payment failed)
## RAG - Retrieval Augmented Generation (Local)

**Problem:** LLM hallucinates if it answers ITSM questions from memory alone.
**Solution:** Ground answers in 300 real past tickets from `itsm.db`.

### Architecture
Query -> Embedding (all-MiniLM-L6-v2, 384-dim) -> Cosine Similarity -> Top-5 Tickets -> Answer

### Files
- `rag_build.py` - Builds index: embeds tickets, saves `rag_index.pkl`
- `rag_query.py` - Retrieval only: `python3 rag_query.py "high priority network issue"`
- `rag_answer.py` - Full RAG: retrieval + grounded answer

### How to Run
```bash
export HF_HUB_OFFLINE=1
python3 rag_build.py
python3 rag_query.py "high priority network issue"
python3 rag_answer.py "How to handle high priority network issue?"
