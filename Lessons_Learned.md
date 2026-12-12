📝 LESSONS LEARNED - SLA AI Agent Project
Project: SLA AI Agent Dashboard with Ollama LLM
Date: 12 Dec 2026
Author: Vijayan Aravamudhan
Tech Stack: Python, Streamlit, Plotly, Pandas, Ollama (Local LLM), Excel
1. What Worked Well
Local LLM works: Ollama + Streamlit successfully built a working AI Agent without paid API.Ask AI Chat: Users can ask free-text questions like "Which team needs more help?" and get answers from real Excel data.Pattern Analysis: AI Training Insights (Category / Team / Agent / Month / Weekday) correctly identified Cloud Infrastructure (1487.1 mins) and Saturday (1928 mins) as slowest.Dashboard + Filters: Filters, KPIs, big bar charts made data easy to understand.Final Model Works: After switching to Qwen 2.5:7b, AI correctly answered "Cloud Ops - 1487.1 mins needs more help".2. What Went Wrong / Challenges
LL-01: Small LLM Hallucinates Rankings
Issue: Llama 3.2:1b gave wrong "slowest team".First said SecOps (1406.9) is slowest, then said Engineering Tier 2 (1319.9) is slowest.Correct answer was Cloud Ops (1487.1).Root Cause: 1B model is too small to correctly rank numbers from a dict.LL-02: Prompt Engineering Matters More Than Code
Issue: Added RULES like "FIRST item is slowest" + ALL CAPS "DO NOT GUESS".Result: Made it WORSE — AI returned only "5" instead of a full answer. Small models get confused by strict numbered rules.Fix: Simplified prompt to plain human language: "You are a helpful SLA analyst... answer in 2-3 sentences". This fixed the "5" bug and restored full sentences, but ranking still slightly off.Lesson: With small LLMs, simple, conversational prompts work better than strict, rule-heavy prompts. Avoid ALL CAPS, numbered RULES, and complex instructions.LL-03: Model Selection Is Critical
Lesson: For number/ranking tasks, use bigger model.Action: Switch from llama3.2:1b to qwen2.5:7b in llm_summary.py.LL-04: Bigger Model Fixed It ✅ (NEW)
Action Taken:Changed llm_summary.py: "model": "llama3.2:1b" → "model": "qwen2.5:7b"Added "temperature": 0.2 → less creative, more accurate with numbersAdded "num_predict": 500 + "timeout": 120Ran: ollama pull qwen2.5:7b (4.7 GB)Test Question: Which team needs more help and why?Before (Llama 1B): Wrong - SecOps / Engineering Tier 2 / just "5"After (Qwen 7B): CORRECT - "Cloud Ops team needs more help as they have the highest average ticket resolution time of 1487.1 minutes..."Trade-off: Slightly slower (10-20 sec vs 2 sec) but much more accurate. Worth it!Lesson: For production AI Agent, don't use smallest model just because it's fast.3. Final Working Code
llm_summary.py:pythonimport requests

def get_llm_summary(prompt):
    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "qwen2.5:7b",
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.2,
                    "num_predict": 500
                }
            },
            timeout=120
        )
        data = response.json()
        return data.get("response", "No response from AI")
    except Exception as e:
        return f"Error connecting to Ollama: {e}"Final Prompt That Worked (in dashboard.py):pythonprompt = f"""
You are a helpful SLA analyst.
Here is the data:
Slowest Category: {ins['by_category'].to_dict()}
Slowest Team: {ins['by_team'].to_dict()}
Slowest Agent: {ins['by_person'].to_dict()}
By Month: {ins['by_month'].to_dict()}
By Weekday: {ins['by_weekday'].to_dict()}
Breach by Category: {ins['breach_by_category'].to_dict()}
Total Tickets: {len(filtered_df)}, Breach Rate: {breach_rate:.1f}%
Question from user: {user_question}
Please answer in 2-3 sentences using the numbers above, and give one helpful suggestion.
"""4. Recommendation For Next Project
Always test LLM with ranking questions first (e.g. "which is slowest?").Start with simple prompt, add complexity only if needed.Use 7B+ model for production, 1B only for demo/speed.Set temperature low (0.2) for factual / number tasks.Validate LLM answer against chart values before trusting it.

LL-05: Validation Test Passed ✅Test 1: Which team needs more help? → Correct: Cloud Ops 1487.1Test 2: Why is Saturday so slow? → Correct: Saturday 1928.5Lesson: Always test AI Agent with 2-3 known answers before calling it "done". If it passes known tests, you can trust it on unknown questions.
LL-06: CSAT Analysis - Slow = Unhappy ✅Action: Added CSAT by Category / Team charts + added CSAT data to AI prompt.Test Question: Does slow resolution cause low CSAT?Answer: Correct - AI identified Access & Permissions + Cloud Infrastructure have both high resolution time AND low CSAT.Lesson: AI Agent becomes more valuable when you give it TWO related datasets to correlate, not just one. Correlation = business insight.