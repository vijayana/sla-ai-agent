"""Shared fixtures: a small synthetic tickets DB, so tests never touch itsm.db."""
import os
import sqlite3

import pandas as pd
import pytest

os.environ.pop("SLA_OWN_DATA", None)  # before config is imported: tests always start on demo data

ROWS = [
    # ticket_id, client, priority, category, team, agent, channel, status, created_at,
    # resp_target, resp_actual, resp_status, res_target, res_actual, res_status, csat
    ("INC-1", "Acme", "P1 - Critical", "Network & Connectivity", "Infrastructure Team", "Ana", "Phone", "Resolved", "2026-11-23 09:00:00", 15, 40, "Breached", 240, 600.0, "Breached", 2.0),
    ("INC-2", "Acme", "P2 - High", "Network & Connectivity", "Infrastructure Team", "Ana", "Portal", "Resolved", "2026-11-24 10:00:00", 30, 10, "Met", 480, 200.0, "Met", 5.0),
    ("INC-3", "Bolt", "P3 - Medium", "Billing & Account", "Customer Operations", "Ben", "Email", "Closed", "2026-11-25 11:00:00", 120, 60, "Met", 1440, 300.0, "Met", 4.0),
    ("INC-4", "Bolt", "P2 - High", "Billing & Account", "Customer Operations", "Ben", "Email", "Pending Vendor", "2026-11-28 12:00:00", 30, 20, "Met", 480, 900.0, "Breached", 3.0),
    ("INC-5", "Core", "P4 - Low", "Hardware & Endpoint", "Field Services", "Cal", "Live Chat", "Resolved", "2026-11-29 13:00:00", 240, 100, "Met", 2880, 150.0, "Met", 5.0),
    ("INC-6", "Core", "P1 - Critical", "Security & Compliance", "SecOps Team", "Dee", "Phone", "Resolved", "2026-10-01 08:00:00", 15, 5, "Met", 240, 100.0, "Met", 4.0),
    ("INC-7", "Dune", "P3 - Medium", "Database & Storage", "DBA Operations", "Eli", "Portal", "Resolved", "2026-10-02 08:00:00", 120, 30, "Met", 1440, 2000.0, "At Risk", 3.0),
    ("INC-8", "Dune", "P2 - High", "Billing & Account", "Customer Operations", "Ben", "Phone", "Resolved", "2026-09-05 08:00:00", 30, 15, "Met", 480, 120.0, "Met", 5.0),
]
COLUMNS = [
    "ticket_id", "client_account", "priority", "category", "assigned_team", "assigned_agent",
    "channel", "status", "created_at", "response_sla_target_mins", "actual_response_mins",
    "response_sla_status", "resolution_sla_target_mins", "actual_resolution_mins",
    "resolution_sla_status", "csat_score_1_5",
]


@pytest.fixture(autouse=True)
def temp_llm_log(monkeypatch, tmp_path):
    """Tests never write to the real llm_log.db."""
    import llm_log

    monkeypatch.setattr(llm_log, "LOG_DB", str(tmp_path / "llm_log.db"))


@pytest.fixture(autouse=True)
def temp_llm_cache(monkeypatch, tmp_path):
    """Tests never touch the real llm_cache.db, and the cache starts OFF as in production."""
    import llm_cache

    monkeypatch.setattr(llm_cache, "CACHE_DB", str(tmp_path / "llm_cache.db"))
    monkeypatch.setattr(llm_cache, "ENABLED", False)


@pytest.fixture(autouse=True)
def temp_feedback_db(monkeypatch, tmp_path):
    """Tests never write to the real feedback.db."""
    import feedback

    monkeypatch.setattr(feedback, "FEEDBACK_DB", str(tmp_path / "feedback.db"))


@pytest.fixture(autouse=True)
def temp_eval_scores(monkeypatch, tmp_path):
    """Tests never write to the real eval_scores.json."""
    import check_eval_gate

    monkeypatch.setattr(check_eval_gate, "SCORES_FILE", tmp_path / "eval_scores.json")


@pytest.fixture
def tickets_df():
    df = pd.DataFrame(ROWS, columns=COLUMNS)
    created = pd.to_datetime(df["created_at"])
    df["first_response_at"] = (created + pd.to_timedelta(df["actual_response_mins"], unit="min")).astype(str)
    resolved = (created + pd.to_timedelta(df["actual_resolution_mins"], unit="min")).astype(str)
    df["resolved_at"] = resolved.where(df["status"].isin(["Resolved", "Closed"]), None)
    return df


@pytest.fixture
def db_path(tmp_path, tickets_df):
    path = tmp_path / "itsm.db"
    with sqlite3.connect(path) as conn:
        tickets_df.to_sql("tickets", conn, index=False)
    conn.close()
    return str(path)


@pytest.fixture
def patch_db(monkeypatch, db_path):
    """Point every module's DB constant at the fixture DB."""
    import ask_data
    import auto_triage
    import executive_brief

    monkeypatch.setattr(ask_data, "DB", db_path)
    monkeypatch.setattr(auto_triage, "DB", db_path)
    monkeypatch.setattr(executive_brief, "DB_PATH", db_path)
    return db_path


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload
