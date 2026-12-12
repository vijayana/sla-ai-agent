
import streamlit as st
import altair as alt
import pandas as pd
from sqlalchemy import create_engine
from datetime import datetime
from llm_summary import get_llm_summary


st.set_page_config(page_title="SLA AI Agent - Dashboard", layout="wide")
st.title("📊 SLA AI Agent - Dashboard")
st.caption("Detection + Prediction | Live from itsm.db")

engine = create_engine('sqlite:///itsm.db')
df = pd.read_sql("SELECT * FROM tickets", engine)

df_breached = df[((df['response_sla_status']=='Breached') | (df['resolution_sla_status']=='Breached')) & (df['status'].isin(['Open','In Progress']))]

df_pred = df[(df['status'].isin(['Open','In Progress'])) & (df['response_sla_status']!='Breached') & (df['resolution_sla_status']!='Breached')].copy()
df_pred['created_at'] = pd.to_datetime(df_pred['created_at'])
now = datetime.now()
df_pred['age_mins'] = ((now - df_pred['created_at']).dt.total_seconds()/60).round(0).astype(int)
df_pred['age_days'] = (df_pred['age_mins'] / 1440).round(0).astype(int)
df_pred['risk_pct'] = (df_pred['age_mins'] / df_pred['resolution_sla_target_mins']*100).round(0).astype(int)
df_pred['risk_label'] = df_pred['risk_pct'].apply(lambda x: "OVERDUE 🔴" if x >= 100 else ("CRITICAL 🔴" if x >= 90 else "HIGH 🟡"))
df_pred = df_pred[df_pred['risk_pct']>=70].sort_values('risk_pct', ascending=False)

col1, col2, col3, col4 = st.columns(4)
col1.metric("🚨 Already Breached", len(df_breached))
col2.metric("🔮 Predicted to Breach", len(df_pred))
col3.metric("📋 Total Open", len(df[df['status'].isin(['Open','In Progress'])]))
col4.metric("✅ Total Tickets", len(df))

st.divider()
st.subheader(f"🚨 Already Breached - {len(df_breached)} Tickets")
if len(df_breached)>0:
    st.dataframe(df_breached[['ticket_id','client_account','priority','category','assigned_agent','status','resolution_sla_status']], use_container_width=True, hide_index=True)
else:
    st.success("No breached tickets!")

st.subheader(f"🔮 Predicted to Breach - {len(df_pred)} Tickets (Risk >=70%)")
if len(df_pred)>0:
    display_df = df_pred[['ticket_id','client_account','priority','category','assigned_agent','status','age_days','risk_pct','risk_label']].copy()
    display_df.columns = ['Ticket','Client','Priority','Category','Agent','Status','Age (Days)','Risk %','Risk Label']
    st.dataframe(display_df, use_container_width=True, hide_index=True)
    st.subheader("📊 Age of At-Risk Tickets (Days)")
    base = alt.Chart(df_pred).encode(
        x=alt.X('ticket_id:N', title='Ticket', sort='-y'),
        y=alt.Y('age_days:Q', title='Age (Days)')
    )
    bars = base.mark_bar(color='#4DA6FF')
    labels = base.mark_text(dy=-10, fontSize=13, fontWeight='bold', color='white').encode(
        text=alt.Text('age_days:Q', format='d')
    )
    chart = (bars + labels).properties(height=350)
    st.altair_chart(chart, use_container_width=True)
    st.caption("Risk >100% = OVERDUE. Age shows how long ticket has been open.")
else:
    st.success("No tickets at risk!")

st.divider()
st.subheader("🏢 Breaches by Client")
if len(df_breached)>0:
    breach_counts = df_breached['client_account'].value_counts().reset_index()
    breach_counts.columns = ['client_account','count']
    base2 = alt.Chart(breach_counts).encode(
        x=alt.X('client_account:N', title='Client', sort='-y'),
        y=alt.Y('count:Q', title='Breached Tickets')
    )
    bars2 = base2.mark_bar(color='#FF6B6B')
    labels2 = base2.mark_text(dy=-10, fontSize=14, fontWeight='bold', color='white').encode(
        text=alt.Text('count:Q')
    )
    chart2 = (bars2 + labels2).properties(height=350)
    st.altair_chart(chart2, use_container_width=True)
st.caption("SLA AI Agent by Vijayan Aravamudhan | Risk = Age / SLA Target")

st.divider()
st.subheader("🤖 AI Insight - Ask LLM (Free Ollama)")

# Let user pick a ticket
ticket_ids = df['ticket_id'].tolist()
selected_id = st.selectbox("Select Ticket for AI Analysis:", ticket_ids)

if st.button("Get AI Insight"):
    ticket_row = df[df['ticket_id'] == selected_id].iloc[0]
    ticket_dict = ticket_row.to_dict()
    
    with st.spinner("AI is thinking..."):
        insight = get_llm_summary(ticket_dict)
    
    st.success(insight)
