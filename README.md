# SLA AI Agent

AI-powered SLA dashboard with local-LLM insights and safe Text-to-SQL.

Ask your SLA data in plain English, see breaches, trends, and AI summaries — all running locally, no data leaves your machine.

![Dashboard](dashboard.png)

## Features

- 📊 Interactive Dashboard - SLA compliance, breaches by team / priority / category, avg resolution time, CSAT
- 💬 Ask Your Data - Ask in plain English, e.g. "Which team breached most in September?"
- 🧠 Local-LLM Insights - Qwen via Ollama summarizes breaches in plain English
- 🔍 Breach Explainer - Plain English why each ticket breached + ✨ Generate AI Summary button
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
dashboard.py    - Streamlit dashboard (3 tabs)
ask_data.py     - Safe Text-to-SQL
llm_summary.py  - Helper to talk to Ollama, for Breach AI Summary
config.py       - ONE place for Ollama model name + URL
insights.py     - Breach Explainer logic: WHY signals
prompts.py      - System prompt for Text-to-SQL
setup_db.py     - Build itsm.db from Excel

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
# Create venv - only once
python3 -m venv venv

# Activate venv - every time you open terminal
source venv/bin/activate

# You will see (venv) at start = success

# Deactivate when done
deactivate
```

### Full Run

```bash
git clone https://github.com/vijayana/sla-ai-agent.git
cd sla-ai-agent
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:7b
ollama serve
python3 setup_db.py
streamlit run dashboard.py
```