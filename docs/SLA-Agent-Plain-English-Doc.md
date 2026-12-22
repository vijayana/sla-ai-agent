# SLA AI Agent - In Plain English
By Vijayan Aravamudhan

## What is it?
A dashboard that helps managers understand SLA breaches - why tickets are late, which team is struggling, and what to do next. All data stays on your laptop.

## 6 Tabs in Plain English

1. Dashboard - How are we doing? Total tickets, how many breached, compliance %, CSAT. Charts by team, priority, category.

2. Ask Your Data - Ask in English, get answer from data. Example: Which team breached most in September? The AI writes SQL safely, shows table + chart.

3. Breach Explainer - Why did this ticket breach? Shows Weekend, High-breach Team, Pending Vendor etc. You can click one ticket to inspect it.

4. Weekly Brief - For your boss. One page: Total, Breached, Compliance, Avg Resolution, CSAT + Summary + Top 3 Actions + Tables by Team / Priority / Category + Top 10 Breached Tickets.

5. Auto-Triage (Rule-Based) - For new tickets. You paste Title + Description. It tells you: Which team should take it, How urgent (P1-P4) and why, What to do next, and shows 3 similar old tickets so you do not start from zero.

6. LLM Health - Can we trust the AI? Shows how fast it answers, how often it fails, and how many test questions it got right.

**Note on Auto-Triage (v1):** This tab is rule-based, not AI. It uses keyword rules to predict Team + Priority, and matches similar tickets by category only. That is fine for v1, and it is labelled honestly as Rule-Based in the app.

**How Similar Tickets work (fixed):** It now shows tickets that went WELL - only SLA Met tickets, sorted fastest first. Before it showed the slowest / breached tickets (e.g. 6,504 mins). Now it shows e.g. 107, 152, 154 mins, Avg 137.7 mins - so you can copy what worked.

**How Suggestions work (fixed):** Suggestions are now keyed on all 8 real categories (Billing & Account, Access & Permissions, Application Bug, Database & Storage, Network & Connectivity, Hardware & Endpoint, Cloud Infrastructure, Security & Compliance), so every category gets a specific action, not a generic fallback.

## Example - Auto-Triage
New ticket: Payment failed, money deducted but invoice unpaid
Result: Team = Customer Operations, Priority = P1 - Critical, Action = Check invoice, check payment gateway logs, refund if needed.
Similar past tickets: 3 fastest Met Billing tickets (e.g. 107 mins, 152 mins, 154 mins).

## How do we know the AI is right?
We ask it questions we already know the answers to. A test asks 26 questions and compares each answer with the correct one. An answer can look right and still be wrong, so we run this test again after every change to the AI's instructions.

## RAG - Search by Meaning
RAG finds the 5 past tickets closest in meaning to your question, then the AI answers using only those tickets and shows their ticket IDs. It works today from Terminal (rag_answer.py), not yet in the dashboard. It can say which team should handle a ticket. It cannot suggest a real fix yet, because the data has no ticket descriptions.

## Roadmap
- Bring RAG into the dashboard
- Predict which open tickets will breach

## Privacy
No data leaves your machine. LLM runs locally via Ollama + Qwen.