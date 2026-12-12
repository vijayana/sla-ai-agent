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
```python
prompt = f"""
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
"""