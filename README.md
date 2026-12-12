# 🔮 SLA AI Agent - Dashboard

An AI-powered SLA Dashboard that analyzes service tickets and answers questions using a local LLM (Ollama) — no paid API needed.

## ✨ Features
- **Dashboard with Filters:** Filter by Category / Team, KPIs, Big Bar Charts
- **AI Training Insights:** Slowest Category / Team / Agent / Month / Weekday / Breach %
- **CSAT Analysis:** Lowest CSAT by Category / Team - Does slow = unhappy?
- **Ask AI Chat:** Ask any question like "Which team needs more help?" and get answer from real data
- **Local LLM:** Uses Ollama - Qwen 2.5:7b, private & free

## 🛠️ Tech Stack
- Python, Streamlit, Plotly, Pandas
- Ollama (Local LLM) - Qwen 2.5:7b
- Excel Data: `sla_service_records_300.xlsx`

## 🚀 How to Run
```bash
# 1. Create venv & install
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 2. Install Ollama model
ollama pull qwen2.5:7b

# 3. Run dashboard
streamlit run dashboard.py
## 📁 Files
- `dashboard.py` - Main Streamlit dashboard
- `insights.py` - Pattern analysis (groupby logic)
- `llm_summary.py` - Ollama LLM connection (Qwen 2.5:7b, temperature 0.2)
- `Lessons_Learned.md` - Full Lessons Learned LL-01 to LL-06
- `sla_service_records_300.xlsx` - Sample SLA data

## 🏁 Final Summary - SLA AI Agent Project

**Goal:** Build a local AI Agent that answers questions from SLA Excel data without paid API.

**What We Built:**
- Streamlit Dashboard with Filters, KPIs, Big Bar Charts
- AI Training Insights: Slowest Category / Team / Agent / Month / Weekday / Breach %
- CSAT Analysis: Lowest CSAT by Category / Team
- Ask AI Chat: User asks any question, LLM answers from real data
- Tech: Python, Streamlit, Plotly, Pandas, Ollama (Local LLM)

**Key Results (Validated):**
- Slowest Category: Cloud Infrastructure - 1487.1 mins
- Slowest Team: Cloud Ops - 1487.1 mins
- Slowest Day: Saturday - 1928.5 mins
- Insight: Slow resolution = Low CSAT (Access & Permissions + Cloud Infrastructure)


**GitHub:** https://github.com/vijayana/sla-ai-agent
**Status:** ✅ Complete, Tested, Documented, Pushed

## 📝 Lessons Learned
Full details: See `Lessons_Learned.md`

**Key Takeaways:**
1. Small LLM (Llama 3.2:1b) hallucinated rankings - said SecOps / Eng Tier 2 instead of Cloud Ops.
3. Simple prompt + Bigger Model (Qwen 2.5:7b) + temperature 0.2 = FIXED. Correct answer: Cloud Ops 1487.1 mins.
4. For number tasks, use 7B+ model, low temperature, and always validate against charts.

## 👤 Author
Vijayan Aravamudhan

## 📁 Files
- `dashboard.py` - Main Streamlit dashboard
- `insights.py` - Pattern analysis (groupby logic)
- `llm_summary.py` - Ollama LLM connection (Qwen 2.5:7b, temperature 0.2)
- `Lessons_Learned.md` - Full Lessons Learned LL-01 to LL-06
- `sla_service_records_300.xlsx` - Sample SLA data

## 🏁 Final Summary - SLA AI Agent Project

**Goal:** Build a local AI Agent that answers questions from SLA Excel data without paid API.

**What We Built:**
- Streamlit Dashboard with Filters, KPIs, Big Bar Charts
- AI Training Insights: Slowest Category / Team / Agent / Month / Weekday / Breach %
- CSAT Analysis: Lowest CSAT by Category / Team
- Ask AI Chat: User asks any question, LLM answers from real data
- Tech: Python, Streamlit, Plotly, Pandas, Ollama (Local LLM)

**Key Results (Validated):**
- Slowest Category: Cloud Infrastructure - 1487.1 mins
- Slowest Team: Cloud Ops - 1487.1 mins
- Slowest Day: Saturday - 1928.5 mins
- Insight: Slow resolution = Low CSAT (Access & Permissions + Cloud Infrastructure)


**GitHub:** https://github.com/vijayana/sla-ai-agent
**Status:** ✅ Complete, Tested, Documented, Pushed

## 📝 Lessons Learned
Full details: See `Lessons_Learned.md`

**Key Takeaways:**
1. Small LLM (Llama 3.2:1b) hallucinated rankings - said SecOps / Eng Tier 2 instead of Cloud Ops.
:q!2. Strict RULES + ALL CAPS prompt made it worse - AI returned only "5".
3. Simple prompt + Bigger Model (Qwen 2.5:7b) + temperature 0.2 = FIXED. Correct answer: Cloud Ops 1487.1 mins.
4. For number tasks, use 7B+ model, low temperature, and always validate against charts.

## 👤 Author
Vijayan Aravamudhan

## 📁 Files
- `dashboard.py` - Main Streamlit dashboard
- `insights.py` - Pattern analysis (groupby logic)
- `llm_summary.py` - Ollama LLM connection (Qwen 2.5:7b, temperature 0.2)
- `Lessons_Learned.md` - Full Lessons Learned LL-01 to LL-06
- `sla_service_records_300.xlsx` - Sample SLA data

## 🏁 Final Summary - SLA AI Agent Project

**Goal:** Build a local AI Agent that answers questions from SLA Excel data without paid API.

**What We Built:**
- Streamlit Dashboard with Filters, KPIs, Big Bar Charts
- AI Training Insights: Slowest Category / Team / Agent / Month / Weekday / Breach %
- CSAT Analysis: Lowest CSAT by Category / Team
- Ask AI Chat: User asks any question, LLM answers from real data
- Tech: Python, Streamlit, Plotly, Pandas, Ollama (Local LLM)

**Key Results (Validated):**
- Slowest Category: Cloud Infrastructure - 1487.1 mins
- Slowest Team: Cloud Ops - 1487.1 mins
- Slowest Day: Saturday - 1928.5 mins
- Insight: Slow resolution = Low CSAT (Access & Permissions + Cloud Infrastructure)


**GitHub:** https://github.com/vijayana/sla-ai-agent
**Status:** ✅ Complete, Tested, Documented, Pushed

## 📝 Lessons Learned
Full details: See `Lessons_Learned.md`

**Key Takeaways:**
1. Small LLM (Llama 3.2:1b) hallucinated rankings - said SecOps / Eng Tier 2 instead of Cloud Ops.
3. Simple prompt + Bigger Model (Qwen 2.5:7b) + temperature 0.2 = FIXED. Correct answer: Cloud Ops 1487.1 mins.
4. For number tasks, use 7B+ model, low temperature, and always validate against charts.

## 👤 Author
Vijayan Aravamudhan
