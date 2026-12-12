# SLA AI Agent

AI-powered SLA dashboard with local-LLM insights and safe Text-to-SQL.

Ask your SLA data in plain English, see breaches, trends, and AI summaries — all running locally, no data leaves your machine.

![Dashboard](dashboard.png)

## Features

- 📊 Interactive Dashboard - SLA compliance, breaches by team / priority / category, avg resolution time, CSAT
- 💬 Ask Your Data - Ask in plain English, e.g. "Which team breached most in September?"
- 🧠 Local-LLM Insights - Qwen via Ollama summarizes breaches in plain English
- 🔒 Safe Text-to-SQL - LLM only proposes SQL. Validator blocks DROP / DELETE / INSERT / UPDATE
- 📈 Plotly Charts - Interactive bar / pie charts

## Tech Stack

- Python 3.10+
- Streamlit - Dashboard
- Plotly - Charts
- Pandas + SQLAlchemy + SQLite (itsm.db) - Data
- Ollama + Qwen2.5:7b - Local LLM
- openpyxl - Excel import
cat >> README.md << 'EOF'

## Project Structure

## Data

- Source: sla_service_records_300.xlsx - 300 tickets
- DB: itsm.db, table tickets
- Date range: 2026-09-01 to 2026-11-29
- Key columns: ticket_id, client_account, priority, category
- assigned_team, assigned_agent, channel, status
- created_at, first_response_at, resolved_at
- resolution_sla_status - Met, Breached, At Risk
- actual_resolution_mins, csat_score_1_5
cat >> README.md << 'EOF'

## Setup

```bash
git clone https://github.com/vijayana/sla-ai-agent.git
cd sla-ai-agent
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:7b
ollama serve
python3 setup_db.py

cat >> README.md << 'EOF'

## Lessons Learned

See Lessons_Learned.md for LL-01 to LL-10:
- LL-01 to LL-06: Dashboard, DB, LLM setup
- LL-07: Missing requirements.txt
- LL-08: Dead sla_agent.py cleanup
- LL-09: Dead scheduler + missing sqlalchemy
- LL-10: Ask Your Data - Safe Text-to-SQL

## Roadmap

1. ✅ Ask Your Data (Text-to-SQL) - DONE
2. Breach Explainer - Plain English why each ticket breached
3. Weekly Executive Brief - One-page narrative + top 3 actions
4. Auto-triage new tickets
5. Resolution Suggester (RAG)
6. Breach Predictor + LLM reasoning

## License

For learning / portfolio use.
EOF

