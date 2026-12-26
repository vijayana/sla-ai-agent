import pandas as pd

from insights import _is_breach, add_breach_explanations, explain_breach, get_insights, normalize_cols, write_breach_summary


def test_normalize_cols():
    df = pd.DataFrame(columns=["Ticket ID", "CSAT Score (1-5)", "Assigned-Team"])
    assert normalize_cols(df).columns.tolist() == ["ticket_id", "csat_score_1_5", "assigned_team"]


def test_is_breach():
    assert _is_breach("Breached") and _is_breach("breach")
    assert not _is_breach("Met") and not _is_breach(None) and not _is_breach(float("nan"))


def test_explain_breach_reports_late_response_and_resolution():
    row = pd.Series({"actual_response_mins": 40, "response_sla_target_mins": 15,
                     "actual_resolution_mins": 600, "resolution_sla_target_mins": 240})
    text = explain_breach(row)
    assert "Late first response: 40 mins (target 15 mins)" in text
    assert "Slow resolution: 10.0 hrs (target 4.0 hrs)" in text


def test_explain_breach_skips_missing_targets():
    row = pd.Series({"actual_resolution_mins": 600, "resolution_sla_target_mins": None})
    assert explain_breach(row) == "No clear delay found - check queue / handoff notes."


def test_explain_breach_without_a_first_response():
    row = pd.Series({"actual_response_mins": None, "response_sla_target_mins": 30, "response_sla_status": "Breached", "status": "In Progress"})
    assert explain_breach(row) == "No first response yet (target 30 mins)"
    assert explain_breach(row.drop("response_sla_target_mins")) == "No first response yet"
    answered = pd.Series({"actual_response_mins": 40, "response_sla_status": "Breached"})  # no target
    assert "first response" not in explain_breach(answered)
    assert "first response" not in explain_breach(pd.concat([row.drop("response_sla_status"), pd.Series({"response_sla_status": "At Risk"})]))


def test_explain_breach_why_signals():
    row = pd.Series({"assigned_team": "Ops", "channel": "Phone", "status": "Pending Vendor"})
    ctx = {"is_weekend": True, "weekend_rate": 50, "weekday_rate": 20,
           "team_rate": 40, "avg_rate": 25, "channel_rate": 35}
    text = explain_breach(row, ctx)
    assert "Weekend arrival" in text
    assert "High-breach team: Ops" in text
    assert "High-breach channel: Phone" in text
    assert "Pending Vendor" in text


def test_add_breach_explanations(tickets_df):
    out = add_breach_explanations(tickets_df)
    breached = out[out["is_breached_any"]]["ticket_id"].tolist()
    assert breached == ["INC-1", "INC-4"]  # resolution OR response breach
    assert out.loc[out["ticket_id"] == "INC-1", "Explanation"].item().startswith("Late first response")
    assert "Pending Vendor" in out.loc[out["ticket_id"] == "INC-4", "Explanation"].item()
    assert out.loc[out["ticket_id"] == "INC-2", "Explanation"].item() == ""


def test_get_insights(tickets_df):
    ins = get_insights(tickets_df)
    assert ins["breach_by_team"]["Infrastructure Team"] == 50.0
    assert ins["by_team"].index[0] == "DBA Operations"  # slowest avg resolution


def _breached(rows):
    """rows: (team, priority, resolution breached?, response breached?)"""
    return pd.DataFrame([{"assigned_team": t, "priority": p,
                          "resolution_sla_status": "Breached" if res else "Met",
                          "response_sla_status": "Breached" if resp else "Met"} for t, p, res, resp in rows])


def test_breach_summary_counts_resolution_response_and_both():
    df = _breached([("Cloud Ops", "P1 - Critical", True, False)] * 3
                   + [("Cloud Ops", "P1 - Critical", False, True)] * 2
                   + [("IAM Support", "P2 - High", True, True)])
    assert write_breach_summary(df).startswith(
        "6 tickets breached SLA: 4 on resolution, 3 on response, and 1 of these on both. "
        "Most breaches by team: Cloud Ops (5) and IAM Support (1). By priority: P1 - Critical (5) and P2 - High (1).")


def test_breach_summary_keeps_everyone_tied_with_third():
    teams = ["Cloud Ops"] * 4 + ["IAM Support"] * 3 + ["DBA Operations"] * 2 + ["SecOps Team"] * 2 + ["Field Services"]
    text = write_breach_summary(_breached([(t, "P3 - Medium", True, False) for t in teams]))
    assert "Cloud Ops (4), IAM Support (3), DBA Operations (2) and SecOps Team (2)." in text
    assert "Field Services" not in text


def test_breach_summary_with_no_breaches():
    assert write_breach_summary(_breached([])) == "No tickets breached SLA."
