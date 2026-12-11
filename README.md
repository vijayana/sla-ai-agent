Icat > README.md << 'EOF'
# SLA AI Agent 🔮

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
## Troubleshooting

### Issue: `zsh: command not found: streamlit` when running dashboard
**Cause:** Virtual environment (venv) was not activated in the new Terminal window. Streamlit is installed inside venv, not globally.

**How to check:**
- If your Terminal prompt does NOT show `(venv)` at the start, venv is OFF.
- Check with: `which python` — should show `.../sla-ai-agent/venv/bin/python`

**Solution:**
```bash
source venv/bin/activate
# Now you should see (venv) in prompt
streamlit run dashboard.py

# If still not found, use:
python -m streamlit run dashboard.py

### Issue: Dashboard charts looked weird - flat bars, Y-axis showed `00`
**Cause:** `st.bar_chart()` cannot handle long ticket IDs on X-axis + Dark Mode. It renders flat bars and cuts off Y-axis labels.

**Solution (Fixed in dashboard.py):**
- Replaced `st.bar_chart()` with Altair charts (`alt.Chart`)
- Added data labels on top of bars using `mark_text(dy=-10)` so values are readable even if axis is cut off
- Age chart: Blue bars with Age (Days) on top, Tooltip shows Ticket / Client / Risk
- Breaches by Client chart: Red bars with Count on top

### Issue: Dashboard tables cut off on right side
**Cause:** Too many columns, table wider than screen.

**Solution:**
- Removed `SLA Target (mins)` column from Predicted table
- Removed `response_sla_status` from Breached table (kept `resolution_sla_status`)
- Added `hide_index=True` to tables to save space

### Best Practice: How to show Age / Days in Corporate Reports
**Don't show decimals for Days.** `89.8 days` looks like a student project.

Corporate standard:
- **Whole Days:** `90 days`, `55 days`, `38 days` - for Executive / Manager dashboards
- **Days + Hours:** `89d 19h` - for ITSM / ServiceNow / Jira
- **Hours:** `14 hrs` - for tickets < 1 day old
- **1 decimal (`38.3 days`):** Only for data analysis, never for exec slides

**Fix applied:**
```python
df_pred['age_days'] = (df_pred['age_mins'] / 1440).round(0).astype(int)
# Chart label: format='d' for integer, not '.1f'


### Issue: Dashboard charts looked weird - flat bars, Y-axis showed `00`
**Cause:** `st.bar_chart()` cannot handle long ticket IDs on X-axis + Dark Mode. It renders flat bars and cuts off Y-axis labels.

**Solution (Fixed in dashboard.py):**
- Replaced `st.bar_chart()` with Altair charts (`alt.Chart`)
- Added data labels on top of bars using `mark_text(dy=-10)` so values are readable even if axis is cut off
- Age chart: Blue bars with Age (Days) on top, Tooltip shows Ticket / Client / Risk
- Breaches by Client chart: Red bars with Count on top

### Issue: Dashboard tables cut off on right side
**Cause:** Too many columns, table wider than screen.

**Solution:**
- Removed `SLA Target (mins)` column from Predicted table
- Removed `response_sla_status` from Breached table (kept `resolution_sla_status`)
- Added `hide_index=True` to tables to save space

### Best Practice: How to show Age / Days in Corporate Reports
**Don't show decimals for Days.** `89.8 days` looks like a student project.

Corporate standard:
- **Whole Days:** `90 days`, `55 days`, `38 days` - for Executive / Manager dashboards
- **Days + Hours:** `89d 19h` - for ITSM / ServiceNow / Jira
- **Hours:** `14 hrs` - for tickets < 1 day old
- **1 decimal (`38.3 days`):** Only for data analysis, never for exec slides

**Fix applied:**
```python
df_pred['age_days'] = (df_pred['age_mins'] / 1440).round(0).astype(int)
# Chart label: format='d' for integer, not '.1f'

## 📊 Dashboard (Streamlit)

![Dashboard](dashboard.png)

### What it shows
- **Already Breached:** Tickets where Response SLA OR Resolution SLA = Breached and Status = Open / In Progress
- **Predicted to Breach:** Open tickets with Risk >= 70%
- **Age (Days):** `(Now - Created_At) / 1440`, rounded to whole days (corporate standard, no decimals)
- **Risk %:** `(Age_Mins / Resolution_SLA_Target_Mins) * 100`, rounded to integer
- **Risk Label:** `OVERDUE` if Risk >= 100%, `CRITICAL` if >= 90%, `HIGH` if 70-90%

### Charts (Altair)
- **Age of At-Risk Tickets:** Blue bars, Age (Days) label on top of each bar, Tooltip = Ticket / Client / Risk
- **Breaches by Client:** Red bars, Count label on top of each bar
- Why Altair? `st.bar_chart()` renders flat bars + `00` Y-axis with long Ticket IDs in Dark Mode. Altair fixes it.

### How to run
```bash
source venv/bin/activate
streamlit run dashboard.py
eof
