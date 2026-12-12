import pandas as pd

def get_insights(df):
    df = df.copy()
    df['Created At'] = pd.to_datetime(df['Created At'], errors='coerce')
    df['Month'] = df['Created At'].dt.strftime('%Y-%m')
    df['Weekday'] = df['Created At'].dt.day_name()
    df['Day'] = df['Created At'].dt.day

    # Use Actual Resolution as "Time to Resolve"
    age_col = 'Actual Resolution (Mins)'

    insights = {}

    # 1. Which Category takes longest?
    insights['by_category'] = df.groupby('Category')[age_col].mean().round(1).sort_values(ascending=False)

    # 2. Which Team takes longest?
    insights['by_team'] = df.groupby('Assigned Team')[age_col].mean().round(1).sort_values(ascending=False)

    # 3. Which Individual takes longest?
    insights['by_person'] = df.groupby('Assigned Agent')[age_col].mean().round(1).sort_values(ascending=False)

    # 4. Which Months / Days take longer?
    insights['by_month'] = df.groupby('Month')[age_col].mean().round(1).sort_values(ascending=False)
    insights['by_weekday'] = df.groupby('Weekday')[age_col].mean().round(1).sort_values(ascending=False)

    # Bonus: Breach Rate
    insights['breach_by_category'] = df.groupby('Category')['Resolution SLA Status'].apply(lambda x: (x=='Breached').mean()*100).round(1).sort_values(ascending=False)
    insights['breach_by_team'] = df.groupby('Assigned Team')['Resolution SLA Status'].apply(lambda x: (x=='Breached').mean()*100).round(1).sort_values(ascending=False)

    return insights

# ===== LL-11: Breach Explainer =====
def explain_breach(row):
    reasons = []

    # 1. Late first response - calculate from timestamps if available
    try:
        created = pd.to_datetime(row.get('Created At'), errors='coerce')
        first_resp = pd.to_datetime(row.get('First Response At'), errors='coerce')
        if pd.notna(created) and pd.notna(first_resp):
            first_mins = (first_resp - created).total_seconds() / 60
            if first_mins > 30:
                reasons.append(f"Late first response: {first_mins:.0f} mins (target 30 mins)")
    except Exception:
        pass

    # 2. Slow resolution
    try:
        actual = float(row.get('Actual Resolution (Mins)', 0) or 0)
        if actual > 240:
            reasons.append(f"Slow resolution: {actual/60:.1f} hrs (target 4 hrs)")
    except Exception:
        pass

    # 3. Priority + Category context
    reasons.append(f"{row.get('Priority')} priority, {row.get('Category')} ticket")

    # 4. Team / Agent
    reasons.append(f"Assigned to {row.get('Assigned Team')} / {row.get('Assigned Agent')}")

    if not reasons:
        return "No clear delay found - check queue / handoff notes."

    return " | ".join(reasons)

def add_breach_explanations(df):
    """Add Explanation column for Breached tickets only."""
    df = df.copy()
    df['Explanation'] = ""
    mask = df['Resolution SLA Status'] == 'Breached'
    df.loc[mask, 'Explanation'] = df[mask].apply(explain_breach, axis=1)
    return df

if __name__ == "__main__":
    df = pd.read_excel('sla_service_records_300.xlsx')
    ins = get_insights(df)
    for k, v in ins.items():
        print(f"\n--- {k} ---")
        print(v)

    # LL-11 test
    df2 = add_breach_explanations(df)
    print("\n--- LL-11 Breach Explainer Sample ---")
    print(df2[df2['Resolution SLA Status'] == 'Breached'][['Ticket ID', 'Explanation']].head(3))