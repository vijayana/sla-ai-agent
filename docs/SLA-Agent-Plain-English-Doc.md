# SLA AGENT - Plain English Doc
### What The Python Code Actually Does

**Prepared By:** Vijayan Aravamudhan
**Project:** KPI / SLA Automation - SLA Agent
**Document No:** MOP-AI-001
**Date:** Dec 2026

---

## 1. In One Line

This code watches your tickets, checks if you are meeting your SLA promise,
warns you BEFORE a ticket breaches, and makes your daily KPI report automatically.

**Before:** You spent 3-4 hours per week making Excel KPI report by hand.
**After:** This code does it in 2 minutes, every day.

---

## 2. What Is SLA? In Plain English

SLA = Promise you made to the customer.

Example:
- P1 ticket = "We will fix in 4 hours"
- P2 ticket = "We will fix in 8 hours"
- P3 ticket = "We will fix in 24 hours"

If you fix AFTER that time = BREACH. You broke the promise.
If you fix BEFORE that time = PASS. You kept the promise.

This code checks that promise for every ticket, automatically.

---

## 3. The Big Picture - 4 Steps

**Step 1: READ** - Read all tickets from Excel / CSV
**Step 2: CALCULATE** - Calculate Response Time, Resolution Time, Breach Yes/No
**Step 3: PREDICT + ANALYSE** - Ask AI: "Which tickets will breach soon? Why are we breaching?"
**Step 4: REPORT** - Make Daily KPI Report + Weekly Executive Brief + Send Alert

That is all the code does. It never changes your tickets. It only reads them.

---

## 4. What Each Python Script Does

### SCRIPT 1: sla_calculator.py - The Calculator
This is the accountant.

1. Opens your file `tickets_raw.csv`
2. Reads one ticket at a time - Ticket ID, Created Date, Priority, First Response Date, Resolved Date, Status
3. For each ticket, it calculates:
   - Response Time = First Response Date MINUS Created Date
   - Resolution Time = Resolved Date MINUS Created Date
4. Then it checks SLA Target:
   - If P1 and Resolution Time MORE than 4 hours = BREACH = YES
   - If LESS than 4 hours = BREACH = NO
   - Same logic for P2, P3 with their own targets
5. It also checks OPEN tickets:
   - If OPEN and already passed SLA = BREACHED ALREADY
   - If OPEN and will pass SLA in next 2 hours = AT RISK
6. Saves all this in `sla_calculated.csv`

### SCRIPT 2: ai_analyser.py - The Brain (Bedrock / Ollama)
This is the smart analyst.

1. Takes `sla_calculated.csv` from Script 1
2. Counts: Total tickets, How many breached, SLA Compliance % = (Passed / Total) x 100
3. Asks AI: "You are SLA Analyst. Tell me SLA %, Which priority breached most, Top 3 reasons, What to fix next week"
4. Sends to AWS Bedrock Claude OR local Ollama
5. AI replies in simple English with summary + reasons + suggestions
6. Script saves AI reply. It checks AI numbers against calculated numbers.

**Fix - LL-13:** Earlier, Ollama address was written twice like `.../api/generate/api/generate`. Fixed to write once only.

### SCRIPT 3: report_generator.py - The Reporter
This is the newspaper maker.

1. Takes numbers from Script 1 + AI summary from Script 2
2. Makes Daily KPI Report with:
   - Today's SLA %, This Week SLA %, This Month SLA %
   - Open, Closed, Breached tickets
   - At-Risk tickets - "Ticket #1234 P1 will breach in 1.5 hrs"
   - Top 3 Breach Reasons
   - AI Suggestions
3. Saves as PDF / Email / Excel
4. Sends at 9:00 AM daily to Manager

### SCRIPT 4: alert_checker.py - The Watchman
This is the security guard who shouts before danger.

1. Runs every 1 hour, automatically
2. Looks at OPEN tickets only
3. Asks: "How much time is left before SLA breach?"
4. If less than 2 hours left, sends Alert:
   > "ALERT: Ticket #1234 P1 will breach in 1.5 hrs - Assign now"
5. Sends to Email / Teams / WhatsApp
6. Writes every alert in `alert_log.csv`

### SCRIPT 5: weekly_brief.py - Weekly Executive Brief (LL-12)
This is the 1-page summary for bosses.

1. Once a week (Monday), looks at 7 days of data
2. Picks only most important things
3. Makes 1-page Brief:
   - This week's SLA % vs Last week
   - How many breaches? Up or Down?
   - Which team / priority breached most?
   - ONE thing to fix next week?

---

## 5. What Data Goes IN, What Comes OUT

**GOES IN:**
Ticket ID, Created Date, Priority (P1/P2/P3), Status, Assigned To, First Response Date, Resolved Date

**COMES OUT:**
Response Time, Resolution Time, Breach Yes/No, SLA Compliance %, At-Risk List, Daily KPI Report, Weekly Executive Brief, Hourly Alerts

**NEVER HAPPENS:**
Code never edits / deletes / closes your real tickets. Only READS. Original data untouched.

---

## 6. Lessons Learned (LL-01 to LL-13)

- LL-01 to LL-11: How to calculate SLA correctly, handle missing dates, avoid duplicate tickets, stop AI hallucination.
- LL-12: Weekly Executive Brief - Boss needs 1-page weekly summary only.
- LL-13: OLLAMA_URL Double Endpoint Bug - Don't write `/api/generate` twice. Write once only.

---

## 7. If Something Breaks, Check This First

1. Is `tickets_raw.csv` present? Date format correct?
2. Is Ollama / Bedrock running? Address correct? Check for double `/api/generate`.
3. Is `sla_calculated.csv` created? If not, Script 1 failed.
4. Is alert sending? Check `alert_log.csv`.

---

![Boss One-Pager](SLA-Agent-Boss-OnePager.png)

**Prepared By: Vijayan Aravamudhan**
**SLA Agent - From Reactive to Proactive.**