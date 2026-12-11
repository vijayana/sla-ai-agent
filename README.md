Icat > README.md << 'EOF'
# SLA AI Agent — V3 Prediction 🔮

Automated SLA Breach Detection + Prediction Agent

## What it does
- **V2 Detection:** Finds tickets that HAVE breached SLA (Open / In Progress only)
- **V3 Prediction (NEW):** Predicts tickets that WILL breach SLA using Risk Score
- **Automated:** Runs daily at 9 AM via macOS launchd — no manual run needed
- **Secure:** Uses .env for Gmail credentials, .gitignore protects secrets

## V3 Prediction Logic
Risk Score = (Now - created_at) / resolution_sla_target_mins * 100

- 🔴 CRITICAL >= 90% — Will breach very soon
- 🟡 HIGH 70-90% — Will breach in next 24h
- 🟢 SAFE < 70% — Ignored

## Latest Run Result
- 🚨 1 Already Breached (P2 - Apex Logistics)
- 🔮 4 Predicted to Breach (Risk >= 70%)
- 📧 Email sent with 2 sections: Breached + Predicted

## Tech Stack
Python, SQLite, Pandas, SQLAlchemy, Gmail SMTP, launchd

## Setup
1. `pip install -r requirements.txt`
2. Create `.env` with GMAIL_EMAIL + GMAIL_APP_PASSWORD
3. `python sla_agent.py`

## Automation
`com.vijayan.slaagent.plist` in ~/Library/LaunchAgents — runs daily 9 AM

## Author
Vijayan Aravamudhan
EOF