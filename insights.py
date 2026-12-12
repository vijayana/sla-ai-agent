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

if __name__ == "__main__":
    df = pd.read_excel('sla_service_records_300.xlsx')
    ins = get_insights(df)
    for k, v in ins.items():
        print(f"\n--- {k} ---")
        print(v)