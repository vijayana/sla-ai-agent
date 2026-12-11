
import os
from dotenv import load_dotenv
load_dotenv()
import smtplib
from email.mime.text import MIMEText
from sqlalchemy import create_engine
import pandas as pd

def plural(n, word, plural_word=None):
    if n == 1:
        return f"{n} {word}"
    return f"{n} {plural_word or word + 's'}"
# --- KEEP YOUR WORKING DETAILS ---

# NEW - SAFE VERSION:
SENDER_EMAIL = os.environ.get("GMAIL_EMAIL", "avijayan@gmail.com")

APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD")
MANAGER_EMAIL = "avijayan@gmail.com"
# -----------------------------------

engine = create_engine('sqlite:///itsm.db')

query = """
SELECT ticket_id, client_account, priority, category, assigned_agent, status,
       response_sla_status, resolution_sla_status
FROM tickets
WHERE (response_sla_status = 'Breached' OR resolution_sla_status = 'Breached')
  AND status IN ('Open', 'In Progress')
ORDER BY 
  CASE priority WHEN 'P1 - Critical' THEN 1 WHEN 'P2 - High' THEN 2 WHEN 'P3 - Medium' THEN 3 ELSE 4 END,
  ticket_id
"""
df = pd.read_sql(query, engine)

total = len(df)
p1_count = len(df[df['priority'] == 'P1 - Critical'])
p2_count = len(df[df['priority'] == 'P2 - High'])
top_client = df['client_account'].value_counts().idxmax() if total > 0 else "N/A"
top_client_count = df['client_account'].value_counts().max() if total > 0 else 0


print(f"Found {plural(total, 'ACTIONABLE breached ticket')} (Open/In Progress)")
print(f"P1: {p1_count} | P2: {p2_count} | Top Client: {top_client} ({top_client_count})")

if total > 0:
    rows = ""
    for _, r in df.iterrows():
        style = "background-color:#ffcccc; font-weight:bold;" if "P1" in str(r['priority']) else ""
        rows += f"<tr style='{style}'><td>{r['ticket_id']}</td><td>{r['client_account']}</td><td>{r['priority']}</td><td>{r['category']}</td><td>{r['assigned_agent']}</td><td>{r['status']}</td><td>{r['response_sla_status']}</td><td>{r['resolution_sla_status']}</td></tr>"

    html = f"""
    <h2>🚨 SLA Breach Alert - {plural(total, 'Actionable Ticket')} Need Attention</h2>
    <div style="background:#fff3cd; padding:15px; border-radius:8px; font-family:Arial;">
      <b>Summary:</b><br>
      🔴 <b>P1 - Critical:</b> {plural(p1_count, 'ticket')} - IMMEDIATE ACTION<br>
      🟠 <b>P2 - High:</b> {plural(p2_count, 'ticket')}<br>
      🏢 <b>Top Affected Client:</b> {top_client} ({plural(top_client_count, 'breach', 'breaches')})<br>    
      📋 <b>Total Actionable:</b> {plural(total, 'ticket')} (Open / In Progress only)
    </div>
    <br>
    <table border="1" cellpadding="8" cellspacing="0" style="border-collapse:collapse; font-family:Arial; font-size:13px;">
      <tr style="background:#333; color:white;"><th>Ticket</th><th>Client</th><th>Priority</th><th>Category</th><th>Agent</th><th>Status</th><th>Response SLA</th><th>Resolution SLA</th></tr>
      {rows}
    </table>
    <p style="font-family:Arial; color:#666;">P1 tickets highlighted in red. Resolved/Closed tickets excluded. Full data in itsm.db</p>
    """

    msg = MIMEText(html, 'html')
    msg['Subject'] = f"🚨 SLA Breach Alert: {total} Actionable ({p1_count} P1-Critical) - Action Required"
    msg['From'] = SENDER_EMAIL
    msg['To'] = MANAGER_EMAIL

    with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
        server.login(SENDER_EMAIL, APP_PASSWORD)
        server.send_message(msg)
    print("V2 Email SENT successfully!")
else:
    print("No actionable breaches - no email sent")
