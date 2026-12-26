import pandas as pd

from executive_brief import _join
from prompts import clean_counts

def normalize_cols(df):
    df = df.copy()
    df.columns = (
        df.columns.str.lower()
        .str.replace(r"[ ()\-]+", "_", regex=True)
        .str.strip("_")
    )
    return df

def get_insights(df):
    df = normalize_cols(df)
    df['created_at'] = pd.to_datetime(df['created_at'], errors='coerce')
    df['month'] = df['created_at'].dt.strftime('%Y-%m')
    df['weekday'] = df['created_at'].dt.day_name()
    df['day'] = df['created_at'].dt.day
    age_col = 'actual_resolution_mins'
    insights = {}
    insights['by_category'] = df.groupby('category')[age_col].mean().round(1).sort_values(ascending=False)
    insights['by_team'] = df.groupby('assigned_team')[age_col].mean().round(1).sort_values(ascending=False)
    insights['by_person'] = df.groupby('assigned_agent')[age_col].mean().round(1).sort_values(ascending=False)
    insights['by_month'] = df.groupby('month')[age_col].mean().round(1).sort_values(ascending=False)
    insights['by_weekday'] = df.groupby('weekday')[age_col].mean().round(1).sort_values(ascending=False)
    insights['breach_by_category'] = df.groupby('category')['resolution_sla_status'].apply(lambda x: (x == 'Breached').mean() * 100).round(1).sort_values(ascending=False)
    insights['breach_by_team'] = df.groupby('assigned_team')['resolution_sla_status'].apply(lambda x: (x == 'Breached').mean() * 100).round(1).sort_values(ascending=False)
    return insights

# ===== LL-11 v3: Breach Explainer - ONE function, REAL targets, WHY signals =====
def _is_breach(val):
    return isinstance(val, str) and 'breach' in val.lower()

def explain_breach(row, ctx=None):
    ctx = ctx or {}
    delays = []
    # P0 fix: NO default targets. If target missing, skip check.
    try:
        a = row.get('actual_response_mins')
        t = row.get('response_sla_target_mins')
        if pd.notna(a) and pd.notna(t) and float(a) > float(t):
            delays.append(f"Late first response: {float(a):.0f} mins (target {float(t):.0f} mins)")
        elif pd.isna(a) and _is_breach(row.get('response_sla_status')):  # an open ticket (LL-40)
            delays.append("No first response yet" + (f" (target {float(t):.0f} mins)" if pd.notna(t) else ""))
    except Exception:
        pass
    try:
        a = row.get('actual_resolution_mins')
        t = row.get('resolution_sla_target_mins')
        if pd.notna(a) and pd.notna(t) and float(a) > float(t):
            delays.append(f"Slow resolution: {float(a)/60:.1f} hrs (target {float(t)/60:.1f} hrs)")
    except Exception:
        pass

    # WHY signals - computed from data, not hardcoded
    why = []
    if ctx.get('is_weekend') and ctx.get('weekend_rate') is not None and ctx['weekend_rate'] > ctx['weekday_rate']:
        why.append(f"Weekend arrival: weekend tickets breach {ctx['weekend_rate']:.0f}% vs {ctx['weekday_rate']:.0f}% weekday")
    if ctx.get('team_rate') is not None and ctx.get('avg_rate') is not None and ctx['team_rate'] > ctx['avg_rate'] + 3:
        why.append(f"High-breach team: {row.get('assigned_team')} breaches {ctx['team_rate']:.0f}% vs {ctx['avg_rate']:.0f}% avg")
    if ctx.get('channel_rate') is not None and ctx.get('avg_rate') is not None and ctx['channel_rate'] > ctx['avg_rate'] + 5:
        why.append(f"High-breach channel: {row.get('channel')} breaches {ctx['channel_rate']:.0f}%")
    status = str(row.get('status', ''))
    if 'pending vendor' in status.lower():
        why.append("Pending Vendor: waiting on outside vendor")

    # P0 fix: fallback CAN happen now - only delays checked
    if not delays and not why:
        return "No clear delay found - check queue / handoff notes."
    return " | ".join(delays + why)

def add_breach_explanations(df):
    df = normalize_cols(df)
    df['created_at'] = pd.to_datetime(df.get('created_at'), errors='coerce')
    # P0 fix: breach = resolution OR response
    res_b = df.get('resolution_sla_status', '').astype(str).str.contains('Breach', case=False, na=False) if 'resolution_sla_status' in df.columns else False
    resp_b = df.get('response_sla_status', '').astype(str).str.contains('Breach', case=False, na=False) if 'response_sla_status' in df.columns else False
    df['is_breached_any'] = res_b | resp_b
    df['is_weekend'] = df['created_at'].dt.day_of_week >= 5
    avg_rate = df['is_breached_any'].mean() * 100
    wk = df.groupby('is_weekend')['is_breached_any'].mean() * 100
    team_rates = df.groupby('assigned_team')['is_breached_any'].mean() * 100 if 'assigned_team' in df.columns else {}
    chan_rates = df.groupby('channel')['is_breached_any'].mean() * 100 if 'channel' in df.columns else {}
    df['Explanation'] = ""
    mask = df['is_breached_any']
    for idx in df[mask].index:
        r = df.loc[idx]
        ctx = {
            'is_weekend': bool(r.get('is_weekend')),
            'weekend_rate': float(wk.get(True, 0)),
            'weekday_rate': float(wk.get(False, 0)),
            'avg_rate': float(avg_rate),
            'team_rate': float(team_rates.get(r.get('assigned_team'), 0)) if hasattr(team_rates, 'get') else None,
            'channel_rate': float(chan_rates.get(r.get('channel'), 0)) if hasattr(chan_rates, 'get') else None,
        }
        df.at[idx, 'Explanation'] = explain_breach(r, ctx)
    return df

def _top(counts, n=3):
    """The n highest counts, plus any name tied with the nth: 'A (17), B (14) and C (14)'."""
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    cut = ranked[min(n, len(ranked)) - 1][1]
    return _join([f"{k} ({v})" for k, v in ranked if v >= cut])


def write_breach_summary(breached_df):
    """The Breach Explainer summary, written by code from the breached tickets. No LLM.
    breached_df is add_breach_explanations output cut to is_breached_any."""
    if breached_df.empty:
        return "No tickets breached SLA."
    res = breached_df["resolution_sla_status"].astype(str).str.contains("Breach", case=False, na=False)
    resp = breached_df["response_sla_status"].astype(str).str.contains("Breach", case=False, na=False)
    lines = [f"{len(breached_df)} tickets breached SLA: {int(res.sum())} on resolution, "
             f"{int(resp.sum())} on response, and {int((res & resp).sum())} of these on both."]
    # Names come from tickets: only allow-listed values are written, anything else is UNRECOGNISED
    teams = clean_counts(breached_df["assigned_team"].value_counts().to_dict(), "assigned_team")
    prios = clean_counts(breached_df["priority"].value_counts().to_dict(), "priority")
    if teams:
        lines.append(f"Most breaches by team: {_top(teams)}.")
    if prios:
        lines.append(f"By priority: {_top(prios)}.")
    return " ".join(lines)


if __name__ == "__main__":
    df = pd.read_excel('sla_service_records_300.xlsx')
    ins = get_insights(df)
    for k, v in ins.items():
        print(f"\n--- {k} ---")
        print(v)
    df2 = add_breach_explanations(df)
    print(f"\n--- LL-11 v3: {df2['is_breached_any'].sum()} breached (resolution OR response) ---")
    print(df2[df2['is_breached_any']][['ticket_id', 'Explanation']].head(3))