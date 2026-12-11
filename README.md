# SLA AI Agent

Daily SLA breach detection agent. Filters 300 tickets → 87 breached → 1 actionable.

## Problem
300 ITSM tickets every morning. 87 breached SLA. Managers waste time finding which ONE actually needs action today.

## Solution
Python agent runs daily at 9 AM:
1. Connects to ITSM DB (SQLite / SQLAlchemy)
2. Finds breached tickets (Open / In Progress)
3. Filters out noise (Closed, On Hold, Waiting)
4. Sends 1 actionable email to manager

## Result
- 300 tickets → 87 breached → 1 actionable (Apex Logistics, P2)
- 99% noise removed
- Manager gets 1 email, not 87

## Tech Stack
- Python, SQLAlchemy, SQLite
- smtplib (Gmail App Password)
- macOS launchd (daily 9 AM automation)
- Git / GitHub

## ✅ Pre-check (Run this BEFORE sla_agent.py)
1. Are you in the right folder? `pwd` -> should end with /sla-ai-agent
2. Is venv activated? `source venv/bin/activate` -> you should see (venv)
3. Are dependencies installed? `pip install python-dotenv sqlalchemy`
4. Does .env exist and have 3 lines? `cat .env` -> GMAIL_EMAIL, GMAIL_APP_PASSWORD, MANAGER_EMAIL - NEVER paste .env in chat / GitHub
5. Is .env protected? `cat .gitignore` -> must contain .env

If all 5 pass, then run:
export $(cat .env | xargs)
python3 sla_agent.py

## How to Run (Mac)
```bash
git clone https://github.com/vijayana/sla-ai-agent.git
cd sla-ai-agent
python3 -m venv venv
source venv/bin/activate
pip install sqlalchemy python-dotenv




