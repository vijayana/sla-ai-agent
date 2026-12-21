import pytest

import ask_data
from ask_data import get_schema, is_safe_sql, run_query


@pytest.mark.parametrize("sql", [
    "SELECT * FROM tickets",
    "select assigned_team, count(*) as count from tickets group by assigned_team limit 100",
    "  SELECT ticket_id FROM tickets;  ",
    "SELECT created_at FROM tickets WHERE created_at > '2026-09-01'",  # 'create' inside a column name is fine
])
def test_safe_sql_accepts_plain_selects(sql):
    assert is_safe_sql(sql)


@pytest.mark.parametrize("sql", [
    "DROP TABLE tickets",
    "DELETE FROM tickets",
    "INSERT INTO tickets VALUES (1)",
    "UPDATE tickets SET status = 'x'",
    "SELECT 1; DROP TABLE tickets",
    "SELECT * FROM tickets; DELETE FROM tickets;",
    "select * from tickets where 1=1 union select 1; delete from tickets",
    "SeLeCt 1 FROM tickets WHERE x IN (DELETE FROM tickets)",
    "",
    "CANNOT_ANSWER",
])
def test_safe_sql_rejects_writes_and_stacked_statements(sql):
    assert not is_safe_sql(sql)


def test_get_schema_lists_tickets_columns(patch_db):
    schema = get_schema()
    assert schema.startswith("Table tickets: ")
    assert "ticket_id" in schema and "resolution_sla_status" in schema


def test_run_query_returns_dataframe(patch_db):
    df = run_query("SELECT ticket_id FROM tickets WHERE resolution_sla_status = 'Breached' ORDER BY ticket_id")
    assert df["ticket_id"].tolist() == ["INC-1", "INC-4"]


def test_ask_llm_for_sql_strips_markdown_fences(monkeypatch):
    calls = {}

    def fake_chat(model, messages):
        calls["prompt"] = messages[0]["content"]
        return {"message": {"content": "```sql\nSELECT 1 FROM tickets\n```"}}

    monkeypatch.setattr(ask_data.ollama, "chat", fake_chat)
    sql = ask_data.ask_llm_for_sql("how many?", "Table tickets: a, b\n")
    assert sql == "SELECT 1 FROM tickets"
    assert "Table tickets: a, b" in calls["prompt"]
    assert calls["prompt"].rstrip().endswith("Question: how many?\nSQL:")
