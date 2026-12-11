import os
from dotenv import load_dotenv
load_dotenv()
import smtplib
from email.mime.text import MIMEText
from sqlalchemy import create_engine
import pandas as pd
from datetime import datetime

def plural(n, word, plural_word=None):
    if n == 1:
        return f"{n} {word}"
    return f"{n} {plural_word or word + 's'}"

SENDER_EMAIL = os.environ.get("GMAIL_EMAIL", "avijayan@gmail.com")
APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD")
MANAGER_EMAIL = "avijayan@gmail.com"

engine = create_engine('sqlite:///itsm.db')

# --- V2: ALREADY BREACHED ---
query_breached = """
SELECT ticket_id, client_account, priority, category, assigned_agent, status,
       response_sla_status, resolution_sla_status
FROM tickets
WHERE (response_sla_status = 'Breached' OR resolution_sla_status = 'Breached')
  AND status IN ('Open', 'In Progress')
ORDER BY 
  CASE priority WHEN 'P1 - Critical' THEN 1 WHEN 'P2 - High' THEN 2 WHEN 'P3 - Medium' THEN 3 ELSE 4 END,
  ticket_id
"""
df_breached = pd.read_sql(query_breached, engine)

# --- V3: PREDICTED TO BREACH ---
# Open tickets NOT yet breached, but aging
query_pred = """
SELECT ticket_id, client_account, priority, category, assigned_agent, status,
       created_at, resolution_sla_target_mins
FROM tickets
WHERE status IN ('Open', 'In Progress')
  AND response_sla_status != 'Breached'
  AND resolution_sla_status != 'Breached'
  AND resolution_sla_target_mins IS NOT NULL
"""
df_pred = pd.read_sql(query_pred, engine)

# Calculate Risk
now = datetime.now()
pred_rows = []
if len(df_pred) > 0:
    df_pred['created_at'] = pd.to_datetime(df_pred['created_at'])
    df_pred['age_mins'] = (now - df_pred['created_at']).dt.total_seconds() / 60
    df_pred['risk_pct'] = (df_pred['age_mins'] / df_pred['resolution_sla_target_mins'] * 100).round(1)
    # Only keep HIGH + CRITICAL
    df_pred = df_pred[df_pred['risk_pct'] >= 70].sort_values('risk_pct', ascending=False)
    print(f"Found {len(df_pred)} tickets PREDICTED to breach (Risk >= 70%)")

total = len(df_breached)
pred_total = len(df_pred)
p1_count = len(df_breached[df_breached['priority'] == 'P1 - Critical'])
p2_count = len(df_breached[df_breached['priority'] == 'P2 - High'])
top_client = df_breached['client_account'].value_counts().idxmax() if total > 0 else "N/A"
top_client_count = df_breached['client_account'].value_counts().max() if total > 0 else 0

print(f"Found {plural(total, 'ACTIONABLE breached ticket')} (Open/In Progress)")
print(f"P1: {p1_count} | P2: {p2_count} | Top Client: {top_client} ({top_client_count})")

if total > 0 or pred_total > 0:
    rows = ""
    for _, r in df_breached.iterrows():
        style = "background-color:#ffcccc; font-weight:bold;" if "P1" in str(r['priority']) else ""
        rows += f"<tr style='{style}'><td>{r['ticket_id']}</td><td>{r['client_account']}</td><td>{r['priority']}</td><td>{r['category']}</td><td>{r['assigned_agent']}</td><td>{r['status']}</td><td>{r['response_sla_status']}</td><td>{r['resolution_sla_status']}</td></tr>"

    pred_html_rows = ""
    for _, r in df_pred.iterrows():
        risk = r['risk_pct']
        label = "🔴 CRITICAL" if risk >= 90 else "🟡 HIGH"
        style = "background-color:#ffcccc; font-weight:bold;" if risk >= 90 else "background-color:#fff3cd;"
        pred_html_rows += f"<tr style='{style}'><td>{r['ticket_id']}</td><td>{r['client_account']}</td><td>{r['priority']}</td><td>{r['category']}</td><td>{r['assigned_agent']}</td><td>{r['status']}</td><td>{int(r['age_mins'])} mins</td><td>{int(r['resolution_sla_target_mins'])} mins</td><td><b>{risk}% - {label}</b></td></tr>"

    pred_section = ""
    if pred_total > 0:
        pred_section = f"""
        <h3>🔮 PREDICTED TO BREACH - {plural(pred_total, 'Ticket')} At Risk (V3)</h3>
        <p>These tickets have NOT breached yet, but have used &gt;=70% of SLA time. Act now to prevent breach.</p>
        <table border="1" cellpadding="8" cellspacing="0" style="border-collapse:collapse; font-family:Arial; font-size:13px;">
          <tr style="background:#6c3483; color:white;"><th>Ticket</th><th>Client</th><th>Priority</th><th>Category</th><th>Agent</th><th>Status</th><th>Age</th><th>SLA Target</th><th>Risk Score</th></tr>
          {pred_html_rows}
        </table><br>
        """

    html = f"""
    <h2>🚨 SLA Alert - {plural(total, 'Breached Ticket')} + {plural(pred_total, 'Predicted Ticket')}</h2>
    <div style="background:#fff3cd; padding:15px; border-radius:8px; font-family:Arial;">
      <b>Summary:</b><br>
      🔴 <b>Already Breached:</b> {plural(total, 'ticket')}<br>
      🔮 <b>Predicted to Breach:</b> {plural(pred_total, 'ticket')} (Risk &gt;=70%)<br>
      🔴 <b>P1 - Critical Breached:</b> {plural(p1_count, 'ticket')}<br>
      🟠 <b>P2 - High Breached:</b> {plural(p2_count, 'ticket')}<br>
      🏢 <b>Top Affected Client:</b> {top_client} ({plural(top_client_count, 'breach', 'breaches')})<br>
    </div>
    <br>
    <h3>🚨 SECTION 1: ALREADY BREACHED (V2)</h3>
    <table border="1" cellpadding="8" cellspacing="0" style="border-collapse:collapse; font-family:Arial; font-size:13px;">
      <tr style="background:#333; color:white;"><th>Ticket</th><th>Client</th><th>Priority</th><th>Category</th><th>Agent</th><th>Status</th><th>Response SLA</th><th>Resolution SLA</th></tr>
      {rows if rows else "<tr><td colspan=8>No breached tickets - Good!</td></tr>"}
    </table>
    <br>
    {pred_section}
    <p style="font-family:Arial; color:#666;">V3 Prediction: Risk = Age / Resolution SLA Target. CRITICAL &gt;=90%, HIGH 70-90%. Resolved/Closed excluded.</p>
    """

    msg = MIMEText(html, 'html')
    msg['Subject'] = f"🚨 SLA Alert: {total} Breached + {pred_total} Predicted ({p1_count} P1) - Action Required"
    msg['From'] = SENDER_EMAIL
    msg['To'] = MANAGER_EMAIL

    with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
        server.login(SENDER_EMAIL, APP_PASSWORD)
        server.send_message(msg)
    print("V3 Email SENT successfully!")
else:
    print("No breached or predicted tickets - no email sent")
