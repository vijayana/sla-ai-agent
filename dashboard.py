import streamlit as st
import pandas as pd
import plotly.express as px
from insights import get_insights
from llm_summary import get_llm_summary

st.set_page_config(page_title="SLA AI Agent", layout="wide")
st.title("🔮 SLA AI Agent - Dashboard")

def big_bar(data, title, y_label="Avg Mins"):
    df_plot = pd.DataFrame({'Label': data.index, 'Value': data.values})
    fig = px.bar(
        df_plot, x='Label', y='Value',
        title=title,
        labels={'Label': '', 'Value': y_label},
        text=[f"{v:.2f}" for v in data.values],
        height=400
    )
    fig.update_layout(xaxis_tickangle=-30)
    st.plotly_chart(fig, use_container_width=True)

@st.cache_data
def load_data():
    df = pd.read_excel('sla_service_records_300.xlsx')
    df['Created At'] = pd.to_datetime(df['Created At'], errors='coerce')
    return df

df = load_data()

st.sidebar.header("Filters")
all_cats = sorted(df['Category'].unique().tolist())
all_teams = sorted(df['Assigned Team'].unique().tolist())
cat_filter = st.sidebar.multiselect("Category", all_cats, default=all_cats, key="cat_filter")
team_filter = st.sidebar.multiselect("Team", all_teams, default=all_teams, key="team_filter")
if not cat_filter:
    cat_filter = all_cats
if not team_filter:
    team_filter = all_teams
filtered_df = df[(df['Category'].isin(cat_filter)) & (df['Assigned Team'].isin(team_filter))]
st.write(f"Showing {len(filtered_df)} of {len(df)} tickets")

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Tickets", len(filtered_df))
col2.metric("Avg Resolution (Mins)", round(filtered_df['Actual Resolution (Mins)'].mean(), 1))
breach_rate = (filtered_df['Resolution SLA Status'] == 'Breached').mean() * 100
col3.metric("Breach Rate %", f"{breach_rate:.1f}%")
col4.metric("Avg CSAT", round(filtered_df['CSAT Score (1-5)'].mean(), 2))

st.subheader("Tickets by Category")
big_bar(filtered_df['Category'].value_counts(), "Tickets by Category", "Count")
st.subheader("Tickets by Status")
big_bar(filtered_df['Resolution SLA Status'].value_counts(), "Tickets by Status", "Count")

st.divider()
st.header("🔮 AI Training Insights - Pattern Analysis")
ins = get_insights(filtered_df)

c1, c2 = st.columns(2)
with c1:
    big_bar(ins['by_category'], "1. Slowest Category")
    big_bar(ins['by_team'], "2. Slowest Team")
with c2:
    big_bar(ins['by_person'], "3. Slowest Agent")
    big_bar(ins['breach_by_category'], "Highest Breach % by Category", "Breach %")

st.subheader("4. When Does It Take Longer?")
m1, m2 = st.columns(2)
with m1:
    big_bar(ins['by_month'], "By Month")
with m2:
    big_bar(ins['by_weekday'], "By Weekday")

# --- NEW: CSAT ANALYSIS ---
st.subheader("5. CSAT vs Speed - Does slow = unhappy?")
csat_by_cat = filtered_df.groupby('Category')['CSAT Score (1-5)'].mean().sort_values()
big_bar(csat_by_cat, "Lowest CSAT by Category", "CSAT (1-5)")
csat_by_team = filtered_df.groupby('Assigned Team')['CSAT Score (1-5)'].mean().sort_values()
big_bar(csat_by_team, "Lowest CSAT by Team", "CSAT (1-5)")

st.divider()
st.header("🤖 AI Insight (Ollama LLM)")
if st.button("Generate AI Insight"):
    with st.spinner("AI is analyzing..."):
        insight_text = f"""
        You are a helpful SLA analyst.
        Slowest Category: {ins['by_category'].to_dict()}
        Slowest Team: {ins['by_team'].to_dict()}
        Slowest Agent: {ins['by_person'].to_dict()}
        By Month: {ins['by_month'].to_dict()}
        By Weekday: {ins['by_weekday'].to_dict()}
        Breach by Category: {ins['breach_by_category'].to_dict()}
        Lowest CSAT Category: {csat_by_cat.to_dict()}
        Lowest CSAT Team: {csat_by_team.to_dict()}
        Total: {len(filtered_df)}, Breach Rate: {breach_rate:.1f}%
        Please give 3 key findings and 3 recommendations.
        """
        summary = get_llm_summary(insight_text)
        st.success(summary)

st.divider()
st.header("💬 Ask AI - Chat with Your Data")
st.write("Ask anything like: Why is Cloud Ops slow? Which agent needs help? Why Saturday is worst? Does slow cause low CSAT?")

user_question = st.text_input(
    "Ask a question about your SLA data:",
    placeholder="e.g. Does slow resolution cause low CSAT?"
)

if st.button("Ask AI 🤖"):
    if user_question:
        with st.spinner("AI is thinking..."):
            prompt = f"""
            You are a helpful SLA analyst.

            Here is the data:
            Slowest Category: {ins['by_category'].to_dict()}
            Slowest Team: {ins['by_team'].to_dict()}
            Slowest Agent: {ins['by_person'].to_dict()}
            By Month: {ins['by_month'].to_dict()}
            By Weekday: {ins['by_weekday'].to_dict()}
            Breach by Category: {ins['breach_by_category'].to_dict()}
            Lowest CSAT Category: {csat_by_cat.to_dict()}
            Lowest CSAT Team: {csat_by_team.to_dict()}
            Total Tickets: {len(filtered_df)}, Breach Rate: {breach_rate:.1f}%

            Question from user: {user_question}

            Please answer in 2-3 sentences using the numbers above, and give one helpful suggestion.
            """
            answer = get_llm_summary(prompt)
            st.success(answer)
    else:
        st.warning("Please type a question first!")

st.divider()
st.subheader("Raw Data")
st.dataframe(filtered_df)