# dashboard.py - SLA Dashboard + Ask Your Data + LL-11 Breach Explainer
import streamlit as st
import pandas as pd
import sqlite3
import plotly.express as px

from ask_data import get_schema, is_safe_sql, ask_llm_for_sql, run_query

st.set_page_config(page_title="SLA AI Agent", layout="wide")
st.title("📊 SLA AI Agent - Dashboard")

DB = "itsm.db"

@st.cache_data
def load_data():
    conn = sqlite3.connect(DB)
    df = pd.read_sql_query("SELECT * FROM tickets", conn)
    conn.close()
    for col in ["created_at", "first_response_at", "resolved_at"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    return df

# ===== LL-11 v2: Breach Explainer (DB column names, REAL targets) =====
def explain_breach_db(row):
    reasons = []
    try:
        actual_resp = float(row.get('actual_response_mins', 0) or 0)
        target_resp = float(row.get('response_sla_target_mins', 30) or 30)
        if actual_resp > target_resp:
            reasons.append(f"Late first response: {actual_resp:.0f} mins (target {target_resp:.0f} mins)")
    except Exception:
        pass
    try:
        actual_res = float(row.get('actual_resolution_mins', 0) or 0)
        target_res = float(row.get('resolution_sla_target_mins', 240) or 240)
        if actual_res > target_res:
            reasons.append(f"Slow resolution: {actual_res/60:.1f} hrs (target {target_res/60:.1f} hrs)")
    except Exception:
        pass
    reasons.append(f"{row.get('priority')} priority, {row.get('category')} ticket")
    reasons.append(f"Assigned to {row.get('assigned_team')} / {row.get('assigned_agent')}")
    return " | ".join(reasons) if reasons else "No clear delay found - check queue / handoff notes."

df = load_data()

# ===== TABS =====
tab1, tab2, tab3 = st.tabs(["📊 Dashboard", "💬 Ask Your Data", "🔍 Breach Explainer"])

# ================= TAB 1 - DASHBOARD =================
with tab1:
    st.subheader("SLA Overview")

    total = len(df)
    breached = len(df[df["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False)]) if "resolution_sla_status" in df.columns else 0
    compliance = round((total - breached) / total * 100, 1) if total > 0 else 0
    avg_res = round(df["actual_resolution_mins"].mean(), 1) if "actual_resolution_mins" in df.columns else 0
    avg_csat = round(df["csat_score_1_5"].mean(), 2) if "csat_score_1_5" in df.columns else 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Tickets", total)
    c2.metric("Breached", breached)
    c3.metric("SLA Compliance %", f"{compliance}%")
    c4.metric("Avg CSAT", f"{avg_csat} / 5")

    st.divider()

    col1, col2, col3 = st.columns(3)
    with col1:
        team_filter = st.multiselect("Team", sorted(df["assigned_team"].dropna().unique().tolist()), default=sorted(df["assigned_team"].dropna().unique().tolist()))
    with col2:
        prio_filter = st.multiselect("Priority", sorted(df["priority"].dropna().unique().tolist()), default=sorted(df["priority"].dropna().unique().tolist()))
    with col3:
        status_filter = st.multiselect("Resolution SLA Status", sorted(df["resolution_sla_status"].dropna().unique().tolist()), default=sorted(df["resolution_sla_status"].dropna().unique().tolist()))

    filtered = df[
        (df["assigned_team"].isin(team_filter)) &
        (df["priority"].isin(prio_filter)) &
        (df["resolution_sla_status"].isin(status_filter))
    ]

    st.caption(f"Showing {len(filtered)} of {total} tickets")

    ch1, ch2 = st.columns(2)
    with ch1:
        st.subheader("Breaches by Team")
        breach_by_team = filtered[filtered["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False)].groupby("assigned_team").size().reset_index(name="breaches")
        if not breach_by_team.empty:
            fig = px.bar(breach_by_team, x="assigned_team", y="breaches", title="Breaches by Team", color="breaches")
            st.plotly_chart(fig, width='stretch')
        else:
            st.info("No breaches in filtered data")

    with ch2:
        st.subheader("Breaches by Priority")
        breach_by_prio = filtered[filtered["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False)].groupby("priority").size().reset_index(name="breaches")
        if not breach_by_prio.empty:
            fig2 = px.pie(breach_by_prio, names="priority", values="breaches", title="Breaches by Priority")
            st.plotly_chart(fig2, width='stretch')
        else:
            st.info("No breaches in filtered data")

    ch3, ch4 = st.columns(2)
    with ch3:
        st.subheader("Avg Resolution Time by Team (mins)")
        avg_by_team = filtered.groupby("assigned_team")["actual_resolution_mins"].mean().reset_index()
        fig3 = px.bar(avg_by_team, x="assigned_team", y="actual_resolution_mins", title="Avg Resolution Time")
        st.plotly_chart(fig3, width='stretch')

    with ch4:
        st.subheader("Tickets by Category")
        cat_counts = filtered.groupby("category").size().reset_index(name="count").sort_values("count", ascending=False)
        fig4 = px.bar(cat_counts, x="category", y="count", title="Tickets by Category")
        st.plotly_chart(fig4, width='stretch')

    st.subheader("Ticket Details")
    st.dataframe(filtered, width='stretch')

# ================= TAB 2 - ASK YOUR DATA =================
with tab2:
    st.subheader("Ask your data in plain English")
    st.caption("Example: Which team breached most in September? | Show breach % by priority | Top 5 clients with most breaches")
    st.caption("Table: tickets | Breach column: resolution_sla_status (Met, Breached, At Risk) | Date: created_at (2026-09 to 2026-11) | Team: assigned_team | Client: client_account")

    q = st.text_input("Your question:", placeholder="Which team breached most in September?", key="ask_q")

    if st.button("Ask", key="ask_btn"):
        if not q:
            st.warning("Type a question first")
        else:
            with st.spinner("Thinking..."):
                schema = get_schema()
                sql = ask_llm_for_sql(q, schema)

            st.code(sql, language="sql")

            if sql == "CANNOT_ANSWER" or not is_safe_sql(sql):
                st.warning("I can't answer that safely with the available columns. Try rephrasing.")
            else:
                try:
                    result_df = run_query(sql)
                    st.dataframe(result_df, width='stretch')
                    st.caption(f"{len(result_df)} rows")
                    if len(result_df.columns) == 2 and len(result_df) > 0 and pd.api.types.is_numeric_dtype(result_df.iloc[:, 1]):
                        fig = px.bar(result_df, x=result_df.columns[0], y=result_df.columns[1], title=q)
                        st.plotly_chart(fig, width='stretch')
                except Exception as e:
                    st.error(f"SQL failed: {e}")
                    st.info("Tip: Check if the column name in SQL matches the schema above.")

# ================= TAB 3 - LL-11 BREACH EXPLAINER =================
with tab3:
    st.subheader("🔍 Breach Explainer - Why did it breach?")
    st.caption("Plain English reason for each breached ticket. Uses REAL SLA targets from response_sla_target_mins / resolution_sla_target_mins.")

    breached_df = df[df["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False)].copy()
    if breached_df.empty:
        st.info("No breached tickets found.")
    else:
        breached_df["Explanation"] = breached_df.apply(explain_breach_db, axis=1)
        st.caption(f"{len(breached_df)} breached tickets")
        cols = [c for c in ["ticket_id", "created_at", "priority", "category", "assigned_team", "assigned_agent", "actual_resolution_mins", "Explanation"] if c in breached_df.columns]
        st.dataframe(breached_df[cols], width='stretch')

        st.divider()
        st.subheader("Inspect one ticket")
        ticket_ids = breached_df["ticket_id"].astype(str).tolist() if "ticket_id" in breached_df.columns else []
        selected = st.selectbox("Pick Ticket ID:", ticket_ids)
        if selected:
            row = breached_df[breached_df["ticket_id"].astype(str) == selected].iloc[0]
            st.info(row["Explanation"])
            st.write(f"Created: {row.get('created_at')} | First Response: {row.get('first_response_at')} | Resolved: {row.get('resolved_at')}")
            st.write(f"Team: {row.get('assigned_team')} | Agent: {row.get('assigned_agent')} | Client: {row.get('client_account')}")