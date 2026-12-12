# SLA AI Agent 🔮
Automated SLA Breach Detection + Prediction Agent

An AI-powered agent that automatically detects SLA breaches, predicts tickets at risk, visualizes them in a dashboard, and uses a FREE local LLM to suggest root-cause + next action.

![Dashboard](dashboard.png)

## ✨ Features
- ✅ Breach Detection: Flags tickets where Response SLA OR Resolution SLA = Breached
- 📊 Breach Prediction: Predicts tickets likely to breach with Risk Score
- 📈 Interactive Dashboard: Streamlit + Altair charts, filter by Client / Priority / Risk
- 🤖 AI Insight - NEW! Free local LLM (Ollama + Llama 3.2) gives root-cause + next action. No API key, no cost, works offline.
- 📧 Email Alerts: Auto email for breached / high-risk tickets
- 🔄 Automation: GitHub Actions ready

## 🛠️ Tech Stack
- Language: Python 3.11
- Data: Pandas, NumPy
- Dashboard: Streamlit, Altair
- LLM: Ollama + Llama 3.2 (Local, Free)
- Automation: GitHub Actions

## 📁 Project Structure

- dashboard.py - Streamlit Dashboard + AI Insight UI
- llm_summary.py - Free LLM (Ollama) - Root Cause + Next Action
- sla_agent.py - Core SLA logic
- send_email.py - Email alerts
- dashboard.png - Dashboard screenshot
- requirements.txt - Dependencies
- README.md - This file
- 
## 📊 Dashboard
### Charts (Altair)
- Age of At-Risk Tickets: Blue bars, Age label on top, Tooltip = Ticket / Client / Risk
- Breaches by Client: Red bars, Count label on top
- Why Altair? st.bar_chart() renders flat bars + 00 Y-axis in Dark Mode. Altair fixes it.

### Filters
- Filter by Client, Priority, Risk Label
- Search by Ticket ID

## 🤖 AI Insight - NEW! (Free Local LLM)
No OpenAI API key needed. Uses Ollama on your Mac.
For any ticket, AI explains:
1. Why it might be stuck
2. What action to take next

Example:
> Ticket INC001 for Cisco, P1, 90 days old, 9000% Risk
> AI: "Likely stuck due to vendor dependency. Action: Escalate to senior engineer + email client today."

Setup (One-time):
```bash
brew install ollama
ollama pull llama3.2
```
Use: Dashboard -> Select ticket -> Click Get AI Insight
Test: python llm_summary.py

## 📧 Email Alerts
- Sends email when ticket breaches or Risk >= 70%
- Includes Ticket ID, Client, Priority, Age, Risk %
- Configure SMTP in send_email.py

## 🚀 How to Run
```bash
git clone https://github.com/vijayana/sla-ai-agent.git
cd sla-ai-agent
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
streamlit run dashboard.py

```

## 📈 Future Improvements
- [ ] Add AI Insight to Email Alerts
- [ ] Chat with your tickets
- [ ] Auto-assign tickets via AI
- [ ] Connect to real ServiceNow / Jira API

## 📝 Lessons Learned

Full details: See `Lessons_Learned.md`

**Key Takeaways:**
1. Small LLM (Llama 3.2:1b) hallucinated rankings - said SecOps / Eng Tier 2 instead of Cloud Ops.
2. Strict RULES + ALL CAPS prompt made it worse - AI returned only "5".
3. Simple prompt + Bigger Model (Qwen 2.5:7b) + temperature 0.2 = FIXED. Correct answer: Cloud Ops 1487.1 mins.
4. For number tasks, use 7B+ model, low temperature, and always validate against charts.

## 👨‍💻 Author
**Vijayan Aravamudhan**
GitHub: https://github.com/vijayana

---
⭐ If you like this project, give it a star!
