# SLA AI Agent 🔮
Automated SLA Breach Detection + Prediction Agent

An AI-powered agent that automatically detects SLA breaches, predicts tickets at risk of breaching, visualizes them in a dashboard, and uses a FREE local LLM to suggest root-cause + next action.

![Dashboard](dashboard.png)

## ✨ Features
- ✅ **Breach Detection:** Automatically flags tickets where Response SLA OR Resolution SLA = Breached
- 📊 **Breach Prediction:** Predicts tickets likely to breach with Risk Score
- 📈 **Interactive Dashboard:** Streamlit + Altair charts, filter by Client / Priority / Risk
- 🤖 **AI Insight - NEW!** Free local LLM (Ollama + Llama 3.2) gives root-cause + next action for any ticket. No API key, no cost, works offline.
- 📧 **Email Alerts:** Auto email for breached / high-risk tickets
- 🔄 **Automation:** GitHub Actions ready

## 🛠️ Tech Stack
- **Language:** Python 3.11
- **Data:** Pandas, NumPy
- **Dashboard:** Streamlit, Altair
- **LLM:** Ollama + Llama 3.2 (Local, Free)
- **Automation:** GitHub Actions
- **Version Control:** Git / GitHub

## 📁 Project Structure