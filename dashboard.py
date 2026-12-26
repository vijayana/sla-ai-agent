# dashboard.py - SLA Dashboard + Ask Your Data + LL-11 v3 Breach Explainer + Weekly Brief + Auto-Triage
import re
from datetime import datetime, time
import streamlit as st
import pandas as pd
import sqlite3
import plotly.express as px
from zoneinfo import ZoneInfo

from ask_data import MAX_ROWS, QueryTimeout, answer_question, data_period, forget_answer, single_value, should_chart
from ask_checks import NotAnswered
from insights import add_breach_explanations, write_breach_summary
from executive_brief import get_weekly_stats, get_breach_breakdown, generate_brief_narrative, get_breached_tickets
from breach_risk import LATE, LIKELY_AT, WATCH_AT, data_now, risk, score, share
from auto_triage import CATEGORY_TO_TEAM, predict_triage, find_similar, get_suggestion
from llm_log import load_cache_hits, load_calls, load_evals, response_seconds, summarize
from config import APP_VERSION, OWN_DATA, OWN_DATA_PROBLEM, TICKETS_DB
import llm_cache
import feedback

llm_cache.enable()  # the dashboard reuses answers; the evals never do

st.set_page_config(page_title="SLA AI Agent", layout="wide")
st.title("📊 SLA AI Agent - Dashboard")
st.caption(f"Version {APP_VERSION}")  # on its own: pilot_sim.py looks for exactly this text
st.caption(f"Data: {'your own ticket file' if OWN_DATA else 'demo tickets'}")
if OWN_DATA_PROBLEM:
    st.error(OWN_DATA_PROBLEM)
    st.stop()
# On a phone the seven tabs wrap onto more lines; otherwise half of them are off the screen
st.html("<style>@media (max-width: 640px) {[data-testid='stTabs'] [role='tablist'] {flex-wrap: wrap}}</style>")
# Streamlit caps a filter at about 4 lines and scrolls the rest; without the cap every chosen value is visible
st.html("<style>[data-testid='stMultiSelect'] div:has(> [data-testid='stMultiSelectTagsContainer']) "
        "{max-height: none}</style>")


def browser_tz():
    """The browser's time zone, or None (this machine's zone) when it is missing or not a real zone."""
    try:
        return ZoneInfo(st.context.timezone or "")
    except (KeyError, ValueError, OSError):  # unknown name, malformed name, unreadable file
        return None


def saved_note(info, flag):
    """On a cached answer: when it was saved, and a button that asks Qwen again on the next run."""
    if info.get("saved_at"):
        st.caption(f"💾 Saved answer from {llm_cache.saved_label(info['saved_at'], browser_tz())}")
        st.button("Generate again", key=f"{flag}_btn", on_click=st.session_state.__setitem__, args=(flag, True))

DB = TICKETS_DB

@st.cache_data
def load_data():
    conn = sqlite3.connect(DB)
    df = pd.read_sql_query("SELECT * FROM tickets", conn)
    conn.close()
    for col in ["created_at", "first_response_at", "resolved_at"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    return df

df = load_data()

# Open tickets past their target that the file does not call Breached: the Dashboard and Breach Risk name the same number
last_time = data_now(df, pd.Timestamp.now())
open_now = risk(df, last_time, last_time)
late_open = int((df["ticket_id"].isin(open_now.loc[open_now["Prediction"] == LATE, "Ticket"]) & (df["resolution_sla_status"] != "Breached")).sum())


def late_open_note(breached):
    if late_open:
        st.caption(f"⚠️ {late_open} more open ticket{' is' if late_open == 1 else 's are'} past the resolution target and not in the {breached} "
                   "breached. The compliance % counts them as on time.")

# ===== TABS =====
# FIX 6: Label honestly - Rule-Based
tab1, tab2, tab3, tab_risk, tab4, tab5, tab6 = st.tabs(["Dashboard", "Ask Your Data", "Breach Explainer", "Breach Risk", "Weekly Brief", "Auto-Triage (Rule-Based)", "LLM Health"])

# ================= TAB 1 - DASHBOARD =================
with tab1:
    st.subheader("SLA Overview (all tickets)")
    total = len(df)
    breached = len(df[df["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False)]) if "resolution_sla_status" in df.columns else 0
    resp_breached = len(df[df["response_sla_status"].astype(str).str.contains("Breach", case=False, na=False)]) if "response_sla_status" in df.columns else 0
    compliance = round((total - breached) / total * 100, 1) if total > 0 else 0
    avg_csat = round(df["csat_score_1_5"].mean(), 2) if "csat_score_1_5" in df.columns else 0
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Tickets", total)
    c2.metric("Resolution Breached", breached)
    c3.metric("Response Breached", resp_breached)
    c4.metric("Resolution SLA Compliance %", f"{compliance}%")
    c5.metric("Avg CSAT", f"{avg_csat} / 5")
    st.caption("Breach counts on this tab are resolution breaches. Breach Explainer also counts tickets "
               "that were late on first response. The filters below do not change these five numbers.")
    late_open_note(breached)
    st.divider()
    teams = sorted(df["assigned_team"].dropna().unique().tolist())
    team_filter = st.multiselect("Team", teams, default=teams, wrap=True)
    col1, col2 = st.columns(2)
    with col1:
        prio_filter = st.multiselect("Priority", sorted(df["priority"].dropna().unique().tolist()), default=sorted(df["priority"].dropna().unique().tolist()), wrap=True)
    with col2:
        status_filter = st.multiselect("Resolution SLA Status", sorted(df["resolution_sla_status"].dropna().unique().tolist()), default=sorted(df["resolution_sla_status"].dropna().unique().tolist()), wrap=True)
    filtered = df[(df["assigned_team"].isin(team_filter)) & (df["priority"].isin(prio_filter)) & (df["resolution_sla_status"].isin(status_filter))]
    st.caption(f"Showing {len(filtered)} of {total} tickets")
    if filtered.empty:
        st.info("No tickets match the filters. Choose at least one team, priority and SLA status to see the charts.")
    else:
        ch1, ch2 = st.columns(2)
        with ch1:
            st.subheader("Breaches by Team")
            breach_by_team = filtered[filtered["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False)].groupby("assigned_team").size().reset_index(name="breaches")
            if not breach_by_team.empty:
                fig = px.bar(breach_by_team, x="assigned_team", y="breaches")
                st.plotly_chart(fig, width='stretch')
            else:
                st.info("No breaches in filtered data")
        with ch2:
            st.subheader("Breaches by Priority")
            breach_by_prio = filtered[filtered["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False)].groupby("priority").size().reset_index(name="breaches")
            if not breach_by_prio.empty:
                fig2 = px.pie(breach_by_prio, names="priority", values="breaches")
                st.plotly_chart(fig2, width='stretch')
            else:
                st.info("No breaches in filtered data")
        ch3, ch4 = st.columns(2)
        with ch3:
            st.subheader("Avg Resolution Time by Team (mins)")
            avg_by_team = filtered.groupby("assigned_team")["actual_resolution_mins"].mean().reset_index()
            fig3 = px.bar(avg_by_team, x="assigned_team", y="actual_resolution_mins")
            st.plotly_chart(fig3, width='stretch')
        with ch4:
            st.subheader("Tickets by Category")
            cat_counts = filtered.groupby("category").size().reset_index(name="count").sort_values("count", ascending=False)
            fig4 = px.bar(cat_counts, x="category", y="count")
            st.plotly_chart(fig4, width='stretch')
        st.subheader("Ticket Details")
        st.dataframe(filtered, width='stretch')

# ================= TAB 2 - ASK YOUR DATA =================
with tab2:
    st.subheader("Ask your data in plain English")
    st.caption("Example: Which team breached most in September? | Show breach % by priority | Top 5 clients with most breaches")
    st.caption(f"Table: tickets | Breach column: resolution_sla_status (Met, Breached, At Risk) | Date: created_at ({data_period()}) | Team: assigned_team | Client: client_account")
    with st.form("ask_form"):  # a form, so Enter submits the question
        q = st.text_input("Your question:", placeholder="Which team breached most in September?", key="ask_q")
        asked = st.form_submit_button("Ask", key="ask_btn")
    ask_again = st.session_state.pop("ask_again", False)
    if asked or ask_again:
        # Removed first, so a failed call never leaves an old answer under a new question
        st.session_state.pop("last_answer", None)
        if not q:
            st.warning("Type a question first")
        else:
            info = {}
            with st.spinner("Thinking..."):
                # Only SQL that ran is saved; the query itself runs live every time
                try:
                    sql, result_df, error = answer_question(q, refresh=ask_again, cache_info=info)
                    st.session_state["last_answer"] = {"question": q, "sql": sql, "df": result_df, "error": error, "info": info}
                except Exception as e:  # no SQL came back; uncaught, it would also blank every tab after this one
                    st.error("The local AI did not answer. Check that Ollama is running (`ollama serve`), then ask again.")
                    st.caption(f"Details: {type(e).__name__}: {e}")

    # Drawn from session_state, so the answer stays when another tab is used
    last = st.session_state.get("last_answer")
    if last:
        result_df, error = last["df"], last["error"]
        st.caption(f"Answer to: {last['question']}")
        if last["sql"]:  # none when code stopped the question before the AI was asked
            st.code(last["sql"], language="sql")
        saved_note(last["info"], "ask_again")
        if error == "unsafe":
            st.warning("I can't answer that safely with the available columns. The ticket data may not hold it, or you asked for a "
                       "change, and I only read. Ask about ticket counts, times, SLA or CSAT, for example 'How many P1 tickets breached?'")
        elif isinstance(error, NotAnswered):
            # It can hold names from the data: every sign is escaped, so none becomes a link, picture or formatting
            st.warning(re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", str(error)))
        elif isinstance(error, QueryTimeout):
            st.warning(f"{error} Try a simpler question.")
        elif error is not None:
            st.error(f"SQL failed: {error}")
            st.info("Tip: Check if the column name in SQL matches the schema above.")
        else:
            one = single_value(result_df)
            if one:
                st.metric(label=one[0], value=one[1])
            else:
                st.dataframe(result_df, width='stretch', hide_index=True)
                st.caption(f"{len(result_df)} rows")
            if result_df.attrs.get("truncated"):
                st.info(f"Showing the first {MAX_ROWS} rows only. Ask a narrower question to see the rest.")
            if should_chart(result_df):
                fig = px.bar(result_df, x=result_df.columns[0], y=result_df.columns[1])
                st.plotly_chart(fig, width='stretch')

        with st.expander("👎 Report wrong answer"):
            st.caption(f"About: {last['question']}")
            with st.form("report_form", clear_on_submit=True):
                note = st.text_input("What is wrong? (optional)", key="report_note")
                if st.form_submit_button("Report wrong answer"):
                    report_id = feedback.report(last["question"], last["sql"], note, APP_VERSION)
                    forget_answer(last["question"])  # never show the reported answer as saved again
                    st.session_state.pop("last_answer")
                    st.success(f"Thanks - report #{report_id} saved. It will be checked by hand and may "
                               "become a new test question. This answer will not be reused.")

# ================= TAB 3 - BREACH EXPLAINER =================
with tab3:
    st.subheader("🔍 Breach Explainer - Why did it breach?")
    explained = add_breach_explanations(df)
    breached_df = explained[explained["is_breached_any"]].copy()
    res_count = int(explained["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False).sum())
    st.caption(f"Here a ticket counts as breached if it was late on resolution or on first response, so this tab "
               f"shows {len(breached_df)} breached tickets, more than the {res_count} resolution breaches on the "
               "Dashboard. The Weekly Brief also counts resolution breaches only. WHY signals are worked out live from the data: weekend, high-breach "
               "team or channel, Pending Vendor.")
    if breached_df.empty:
        st.info("No breached tickets found.")
    else:
        st.subheader("Summary")
        st.caption("Written by code from the tickets below.")
        st.write(write_breach_summary(breached_df))
        cols = [c for c in ["ticket_id", "created_at", "priority", "category", "assigned_team", "assigned_agent", "channel", "status", "actual_resolution_mins", "Explanation"] if c in breached_df.columns]
        st.dataframe(breached_df[cols], width='stretch')
        st.divider()
        st.subheader("Inspect one ticket")
        ticket_ids = breached_df["ticket_id"].astype(str).tolist() if "ticket_id" in breached_df.columns else []
        selected = st.selectbox("Pick Ticket ID:", ticket_ids)
        if selected:
            row = breached_df[breached_df["ticket_id"].astype(str) == selected].iloc[0]
            st.info(row["Explanation"])
            first, end = ("not yet" if pd.isna(row.get(c)) else row.get(c) for c in ("first_response_at", "resolved_at"))
            st.write(f"Created: {row.get('created_at')} | First Response: {first} | Resolved: {end}")
            st.write(f"Team: {row.get('assigned_team')} | Agent: {row.get('assigned_agent')} | Client: {row.get('client_account')}")

# ================= BREACH RISK =================
with tab_risk:
    st.subheader("⏳ Breach Risk - Which open tickets will miss their target?")
    st.write(f"Fixed rules, no AI. **Watch** starts at {WATCH_AT}% of the resolution target, **Likely to breach** at {LIKELY_AT}%.")
    st.caption("Resolution target only. The clock also runs at night, on weekends and while waiting for a vendor. "
               "At Risk on the Dashboard is the status stored in the ticket file, not this prediction.")
    when = last_time
    if st.radio("Show:", ["Now", "Look back"], horizontal=True, key="risk_view") == "Look back":
        c1, c2 = st.columns(2)
        day = c1.date_input("Day:", last_time.date(), min_value=df["created_at"].min().date(), max_value=last_time.date(), key="risk_day")
        clock = c2.time_input("Time:", time(12, 0), key="risk_time")
        when = min(pd.Timestamp(datetime.combine(day, clock)), last_time)
        st.caption("Looking back uses the priority, target and team of today: the ticket file holds no history of them. "
                   "What happened is shown for comparison; the prediction does not use it.")
    st.caption(f"Tickets open on {when:%d %b %Y at %H:%M}" + (", the latest time in the data" if when == last_time else ""))
    at_risk = risk(df, when, last_time)
    if at_risk.empty:
        st.info("No tickets were open at that time.")
    else:
        st.dataframe(at_risk, width='stretch', hide_index=True)
    if when == last_time:  # the number is about now
        late_open_note(breached)
    st.subheader("How often is this right?")
    result = score(df, when)
    if not result["finished"]:
        st.info("No finished tickets yet, so this can't be measured.")
    else:
        if result["unclear"]:
            st.warning(f"Do not rely on this file yet: for {share(result['unclear'], result['finished'])} finished tickets the stored result does "
                       "not fit the dates, for example because the SLA clock was paused. The predictions count every hour.")
        st.table(pd.DataFrame([{"Warning": name, "Reached it, and then breached": share(m["breached"], m["reached"]),
                                "Reached it, but did not breach": m["reached"] - m["breached"], "Breached without it": m["missed"]}
                               for name, m in zip((f"Watch ({WATCH_AT}%)", f"Likely to breach ({LIKELY_AT}%)"), result["marks"].values())]).set_index("Warning"))
        st.caption(f"Finished tickets only. For comparison: {share(result['breached'], result['finished'])} of all of them breached. "
                   "Every late ticket passes both marks first, so 0 in the last column is no proof that the rule is good."
                   + ("" if OWN_DATA else " The demo tickets are made up. Real tickets will be less tidy."))

# ================= TAB 4 - WEEKLY EXECUTIVE BRIEF =================
with tab4:
    st.header("📄 Weekly Executive Brief")
    st.write("One-page summary written by code + top 3 actions from the local LLM. No data leaves your machine.")
    st.caption("Breached here means late on resolution. Breach Explainer also counts tickets that were late on first response.")
    period = st.radio("Period:", ["Last 7 days", "Last 30 days", "All data"], horizontal=True)
    days = 7 if period == "Last 7 days" else 30 if period == "Last 30 days" else None
    brief_again = st.session_state.pop("brief_again", False)
    if st.button("✨ Generate Weekly Brief") or brief_again:
        st.session_state.pop("brief", None)
        with st.spinner("Generating brief with local LLM..."):
            stats, label, brief_df = get_weekly_stats(days=days)
            brief = {"period": period, "label": label, "stats": stats}
            if stats is not None:
                info = {}
                breakdown = get_breach_breakdown(brief_df)
                summary, actions = generate_brief_narrative(stats, breakdown, refresh=brief_again, cache_info=info)
                brief.update(breakdown=breakdown, summary=summary, actions=actions, info=info,
                             tickets=get_breached_tickets(brief_df))
            st.session_state["brief"] = brief

    # Kept when another tab is used, but shown only under the period it was made for
    brief = st.session_state.get("brief")
    if brief and brief["period"] == period:
        stats = brief["stats"]
        if stats is None:
            st.warning(f"No tickets found for {brief['label']}")
        else:
            breakdown = brief["breakdown"]
            st.caption(brief["label"])
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Total Tickets", stats['total'])
            c2.metric("Resolution Breached", stats['breached'])
            c3.metric("Compliance %", f"{stats['compliance']}%")
            c4.metric("Avg Resolution", f"{stats['avg_resolution']} mins")
            c5.metric("CSAT", f"{stats['avg_csat']} / 5")
            st.subheader("Executive Summary")
            st.caption("Written by code from the numbers above.")
            st.write(brief["summary"])
            st.subheader("Top 3 Actions")
            st.caption("Written by the AI and checked by code. An action marked Code-written replaced one that failed a check.")
            saved_note(brief["info"], "brief_again")
            for i, action in enumerate(brief["actions"], 1):
                st.write(f"**{i}.** {action}")
            st.subheader("Breach Breakdown")
            col_a, col_b, col_c = st.columns(3)
            with col_a:
                st.write("**By Team**")
                if breakdown['by_team']:
                    team_df = pd.DataFrame(list(breakdown['by_team'].items()), columns=["Team", "Breached"])
                    st.dataframe(team_df, hide_index=True, width='stretch')
                else:
                    st.write("No breaches")
            with col_b:
                st.write("**By Priority**")
                if breakdown['by_priority']:
                    pri_df = pd.DataFrame(list(breakdown['by_priority'].items()), columns=["Priority", "Breached"])
                    st.dataframe(pri_df, hide_index=True, width='stretch')
                else:
                    st.write("No breaches")
            with col_c:
                st.write("**By Category**")
                if breakdown['by_category']:
                    cat_df = pd.DataFrame(list(breakdown['by_category'].items()), columns=["Category", "Breached"])
                    st.dataframe(cat_df, hide_index=True, width='stretch')
                else:
                    st.write("No breaches")
            st.subheader(f"Breached Tickets (showing {len(brief['tickets'])} of {stats['breached']})")
            st.caption("In data order, not ranked.")
            st.dataframe(brief["tickets"], width='stretch')

# ================= TAB 5 - AUTO-TRIAGE + RESOLUTION SUGGESTER =================
with tab5:
    # FIX 6: Honest labeling - rule-based, not AI predicts, similarity by category only
    st.header("🤖 Auto-Triage + Resolution Suggester (Rule-Based)")
    if OWN_DATA:
        st.info("Auto-Triage is not available with your own ticket file: its rules name the demo teams.")
    else:
        st.write("Paste a new ticket — Rule-based triage predicts Team + Priority from keywords and suggests how to resolve it from similar past tickets.")
        st.caption("⚠️ v1 is rule-based (keyword rules + category match), not LLM. Similarity is by category only.")
        title = st.text_input("Ticket Title:", placeholder="e.g. Payment failed for invoice #1234")
        desc = st.text_area("Description:", placeholder="e.g. Customer tried to pay, got error, payment deducted but invoice still unpaid...", height=100)
        cats = sorted(df["category"].dropna().unique().tolist()) if "category" in df.columns else ["Billing & Account", "Technical Issue", "Access & Login"]
        category = st.selectbox("Category:", cats, index=None, placeholder="Choose a category",
                                help="Optional. With none chosen, the team comes from keywords in the ticket.")
        if st.button("🚀 Triage This Ticket"):
            st.session_state.pop("triage", None)
            if not title or not desc:
                st.warning("Please enter both Title and Description")
            else:
                team, priority, reason = predict_triage(title, desc, category or "")
                # No category chosen: use the one the suggested team handles
                used = category or next(c for c, t in CATEGORY_TO_TEAM.items() if t == team)
                st.session_state["triage"] = {
                    "title": title, "team": team, "priority": priority, "reason": reason,
                    "suggestion": get_suggestion(used, team), "similar": find_similar(used, team, limit=3)}

        triage = st.session_state.get("triage")
        if triage:
            st.caption(f"Result for: {triage['title']}")
            c1, c2 = st.columns(2)
            c1.metric("Suggested Team", triage["team"])
            c2.metric("Suggested Priority", triage["priority"])
            st.write(f"**Reason for priority:** {triage['reason']}")
            st.subheader("💡 Suggested Resolution")
            st.success(triage["suggestion"])
            st.subheader("📚 Top 3 Similar Past Tickets")
            sim = triage["similar"]
            if sim.empty:
                st.info("No similar tickets found.")
            else:
                cols = [c for c in ["ticket_id", "category", "assigned_team", "priority", "status", "actual_resolution_mins", "resolution_sla_status"] if c in sim.columns]
                st.dataframe(sim[cols], hide_index=True, width='stretch')
                if "actual_resolution_mins" in sim.columns:
                    st.caption(f"Avg resolution for similar tickets: {round(sim['actual_resolution_mins'].mean(), 1)} mins")
        st.divider()
        st.caption("🗺️ RAG (search by meaning + LLM answer) already works from Terminal: python3 rag_answer.py 'laptop not working'. Next: bring it into this tab.")

# ================= TAB 6 - LLM HEALTH =================
with tab6:
    st.header("🩺 LLM Health")
    st.caption("Speed, failures and accuracy of the local LLM. Stored in llm_log.db on this machine only.")
    calls, evals, hits = load_calls(browser_tz()), load_evals(browser_tz()), load_cache_hits()
    app_calls = calls[calls["feature"] != "llm_eval"]
    ok_secs = response_seconds(app_calls)
    asked = len(app_calls) + len(hits)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("LLM Calls", len(app_calls))
    c2.metric("Error Rate", f"{(app_calls['ok'] == 0).mean() * 100:.1f}%" if len(app_calls) else "-")
    c3.metric("Median Response", f"{ok_secs.median():.1f} s" if len(ok_secs) else "-")
    c5.metric("Saved Answers Used", f"{len(hits) / asked * 100:.0f}%" if asked else "-",
              help=f"{len(hits)} of {asked} answers came from saved answers. Saved answers are not "
                   "counted in LLM Calls or Median Response, so Qwen's speed is shown honestly.")
    if evals.empty:
        c4.metric("Ask Your Data Accuracy", "-")
        st.info("No accuracy score yet. Run: python3 llm_eval.py --runs 3")
    else:
        last = evals.iloc[-1]
        c4.metric("Ask Your Data Accuracy", f"{last['passed']}/{last['total']}")
        st.caption(f"Last accuracy test: {last['ts']} with {last['model']}")
        if last["failed_questions"]:
            st.warning("Wrong answers in the last test:\n\n" + "\n".join(f"- {q}" for q in last["failed_questions"].split("\n")))
    if calls.empty:
        st.info("No LLM calls logged yet. Ask a question in Ask Your Data, then come back.")
    else:
        st.subheader("By Feature")
        st.dataframe(summarize(calls), width='stretch', hide_index=True)
        st.caption("llm_eval = calls made by the accuracy test. They are left out of the numbers at the top.")
        failures = calls[calls["ok"] == 0].tail(10).iloc[::-1]
        if not failures.empty:
            st.subheader("Recent Failures")
            st.dataframe(failures[["ts", "feature", "error"]], width='stretch', hide_index=True)
        st.subheader("Recent Calls")
        st.caption("Real Qwen calls only. Saved answers are counted in Saved Answers Used.")
        st.dataframe(calls.tail(20).iloc[::-1][["ts", "feature", "latency_ms", "output_tokens", "ok", "response"]], width='stretch', hide_index=True)
    st.divider()
    st.subheader("Saved Answers")
    st.caption(f"Answers are saved for {llm_cache.MAX_AGE.days} days in llm_cache.db (at most "
               f"{llm_cache.MAX_ENTRIES}). Ask Your Data saves only the SQL: numbers are always live.")
    if st.button("🗑️ Clear saved answers", key="clear_cache_btn"):
        try:
            st.success(f"Cleared {llm_cache.clear()} saved answers.")
        except Exception as e:
            st.error(f"Could not clear saved answers: {e}")
