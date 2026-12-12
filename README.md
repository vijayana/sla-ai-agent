# 🤖 SLA AI Agent

An AI-powered SLA analytics agent that analyzes 300 ITSM tickets, finds bottlenecks, and answers questions in plain English using local LLM (Ollama).

**GitHub:** https://github.com/vijayana/sla-ai-agent  
**Status:** ✅ Complete, Tested, Documented, Pushed

---

## ✨ Features

| Feature | Description |
| --- | --- |
| 📊 Interactive Dashboard | Filter by Category, Team, Month, Weekday |
| 🤖 AI Analyst (Qwen 2.5:7b) | Ask "Which team is slowest?" — get answer in 2-3 sentences |
| 📈 CSAT Correlation | Slow resolution = Low CSAT (Access & Permissions + Cloud Infra) |
| ⚡ Breach Analysis | Breach rate, slowest category / team / agent |

---

## 🛠️ Tech Stack

| Layer | Tool |
| --- | --- |
| Language | Python |
| Dashboard | Streamlit / Plotly |
| LLM | Ollama — Qwen 2.5:7b (temp 0.2) |
| Data | Excel → SQLite (`itsm.db`) |
| Analysis | Pandas |

---

## 📊 Key Insights

| Metric | Value |
| --- | --- |
| Slowest Team | **Cloud Ops — 1487.1 mins** |
| Slowest Day | **Saturday — 1928.5 mins** |
| Insight | Slow resolution = Low CSAT |

> Access & Permissions + Cloud Infrastructure have both high resolution time AND low CSAT.

---

## 🚀 How to Run

```bash
git clone https://github.com/vijayana/sla-ai-agent.git
cd sla-ai-agent
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:7b
streamlit run dashboard.py