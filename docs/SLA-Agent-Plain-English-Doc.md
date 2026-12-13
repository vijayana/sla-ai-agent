# SLA AI Agent - In Plain English
By Vijayan Aravamudhan

## What is it?
A dashboard that helps managers understand SLA breaches - why tickets are late, which team is struggling, and what to do next. All data stays on your laptop.

## 5 Tabs in Plain English

1. Dashboard - How are we doing? Total tickets, how many breached, compliance %, CSAT. Charts by team, priority, category.

2. Ask Your Data - Ask in English, get answer from data. Example: Which team breached most in September? The AI writes SQL safely, shows table + chart.

3. Breach Explainer - Why did this ticket breach? Shows Weekend, High-breach Team, Pending Vendor etc. You can click one ticket to inspect it.

4. Weekly Brief - For your boss. One page: Total, Breached, Compliance, Avg Resolution, CSAT + Summary + Top 3 Actions + Tables by Team / Priority / Category + Top 10 Breached Tickets.

5. Auto-Triage (NEW) - For new tickets. You paste Title + Description. It tells you: Which team should take it, How urgent (P1-P4) and why, What to do next, and shows 3 similar old tickets so you do not start from zero.

## Example - Auto-Triage
New ticket: Payment failed, money deducted but invoice unpaid
Result: Team = Customer Operations, Priority = P1 - Critical, Action = Check invoice, check payment gateway logs, refund if needed.

## Privacy
No data leaves your machine. LLM runs locally via Ollama + Qwen.
