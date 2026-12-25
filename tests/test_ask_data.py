import pandas as pd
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


@pytest.mark.parametrize("reply,sql,safe", [
    ("SQL: SELECT 1", "SELECT 1", True), ("```sql\nSQL:\nSELECT 1\n```", "SELECT 1", True),
    ("SQL: DELETE FROM tickets", "DELETE FROM tickets", False), ("SQL: CANNOT_ANSWER", "CANNOT_ANSWER", False)])
def test_repeated_sql_label_is_removed_and_the_query_still_checked(patch_db, monkeypatch, reply, sql, safe):
    # LL-32: Qwen repeated the prompt's "SQL:" label, and a correct query was refused
    monkeypatch.setattr(ask_data.ollama, "chat", lambda **k: {"message": {"content": reply}})
    got = ask_data.ask_llm_for_sql("q", "s")
    assert got == sql and is_safe_sql(got) is safe


def test_ask_llm_for_sql_strips_markdown_fences(patch_db, monkeypatch):
    calls = {}

    def fake_chat(model, messages, **kwargs):
        calls["prompt"] = messages[0]["content"]
        return {"message": {"content": "```sql\nSELECT 1 FROM tickets\n```"}}

    monkeypatch.setattr(ask_data.ollama, "chat", fake_chat)
    sql = ask_data.ask_llm_for_sql("how many?", "Table tickets: a, b\n")
    assert sql == "SELECT 1 FROM tickets"
    assert "Table tickets: a, b" in calls["prompt"]
    assert calls["prompt"].rstrip().endswith("Question: how many?\nSQL:")


# --- SQL guard hardening -------------------------------------------------------------

@pytest.mark.parametrize("sql", [
    "WITH b AS (SELECT * FROM tickets WHERE resolution_sla_status = 'Breached') SELECT COUNT(*) FROM b",
    "SELECT * FROM tickets WHERE status = 'Pending Update'",       # banned word inside a string value
    "SELECT * FROM tickets WHERE client_account = 'Drop Zone Ltd'",
    "SELECT * FROM tickets WHERE ticket_id = 'a;b'",               # ';' inside a string value
])
def test_safe_sql_accepts_valid_read_queries(sql):
    assert is_safe_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT load_extension('/tmp/evil.so')",
    "WITH x AS (SELECT 1) DELETE FROM tickets",
    "SELECT 1 -- it's\n; DELETE FROM tickets WHERE 'a'='a'",       # comment + quote trick
    "SELECT 1 /* hidden */ FROM tickets",
])
def test_safe_sql_rejects_tricks(sql):
    assert not is_safe_sql(sql)


def _count(db_path, sql):
    import sqlite3
    with sqlite3.connect(db_path) as c:
        return c.execute(sql).fetchone()[0]


@pytest.mark.parametrize("sql", [
    "CREATE TABLE pwned (x INTEGER)",
    "DELETE FROM tickets",
    "UPDATE tickets SET status = 'x'",
])
def test_run_query_cannot_write_even_if_guard_is_bypassed(patch_db, sql):
    with pytest.raises(Exception):
        run_query(sql)
    assert _count(patch_db, "SELECT COUNT(*) FROM sqlite_master WHERE name = 'pwned'") == 0
    assert _count(patch_db, "SELECT COUNT(*) FROM tickets WHERE status = 'x'") == 0
    assert _count(patch_db, "SELECT COUNT(*) FROM tickets") == 8


def test_run_query_cannot_attach_other_files(patch_db, tmp_path):
    target = tmp_path / "evil.db"
    with pytest.raises(Exception):
        run_query(f"ATTACH DATABASE '{target}' AS evil")
    assert not target.exists()


def test_run_query_does_not_create_missing_db(monkeypatch, tmp_path):
    missing = tmp_path / "missing.db"
    monkeypatch.setattr(ask_data, "DB", str(missing))
    with pytest.raises(Exception):
        run_query("SELECT 1")
    assert not missing.exists()


# --- Stored values in the prompt --------------------------------------------------------

def test_get_column_values_reads_distinct_values_from_db(patch_db):
    values = ask_data.get_column_values()
    assert values["priority"] == ["P1 - Critical", "P2 - High", "P3 - Medium", "P4 - Low"]
    assert values["resolution_sla_status"] == ["At Risk", "Breached", "Met"]
    assert values["status"] == ["Closed", "Pending Vendor", "Resolved"]
    assert "SecOps Team" in values["assigned_team"]


def test_get_column_values_skips_missing_and_high_cardinality_columns(patch_db, monkeypatch):
    assert "nope" not in ask_data.get_column_values(columns=["priority", "nope"])
    monkeypatch.setattr(ask_data, "MAX_VALUES", 3)
    values = ask_data.get_column_values()
    assert "priority" not in values               # 4 values > 3
    assert values["resolution_sla_status"] == ["At Risk", "Breached", "Met"]


def test_schema_lists_exact_values_as_sql_literals(patch_db, monkeypatch):
    import sqlite3

    import config
    monkeypatch.setitem(config.KNOWN_VALUES, "assigned_team", [*config.KNOWN_VALUES["assigned_team"], "O'Brien Ops"])
    with sqlite3.connect(patch_db) as c:
        c.execute("UPDATE tickets SET assigned_team = 'O''Brien Ops' WHERE ticket_id = 'INC-8'")
    c.close()
    schema = get_schema()
    assert "- priority: 'P1 - Critical', 'P2 - High', 'P3 - Medium', 'P4 - Low'" in schema
    assert "'O''Brien Ops'" in schema             # quotes escaped the SQL way


def test_llm_prompt_contains_stored_priority_values(patch_db, monkeypatch):
    """Regression: 'How many P1 tickets are breached?' produced priority = 'P1' (0 rows)."""
    seen = {}

    def fake_chat(model, messages, **kwargs):
        seen["prompt"] = messages[0]["content"]
        return {"message": {"content": "SELECT COUNT(*) AS count FROM tickets WHERE priority = 'P1 - Critical' "
                                       "AND LOWER(resolution_sla_status) LIKE '%breach%'"}}

    monkeypatch.setattr(ask_data.ollama, "chat", fake_chat)
    sql = ask_data.ask_llm_for_sql("How many P1 tickets are breached?", get_schema())
    assert "'P1 - Critical'" in seen["prompt"]
    assert "exact stored values" in seen["prompt"]
    assert is_safe_sql(sql)
    assert run_query(sql)["count"].item() == 1    # fixture has one breached P1 (INC-1)


# --- Single-number results --------------------------------------------------------------

@pytest.mark.parametrize("df,expected", [
    (pd.DataFrame({"count": [3]}), ("count", "3")),
    (pd.DataFrame({"count": [1200]}), ("count", "1,200")),
    (pd.DataFrame({"pct": [76.24]}), ("pct", "76.24")),
    (pd.DataFrame({"avg": [5.0]}), ("avg", "5")),
    (pd.DataFrame({"avg": [None]}, dtype=float), ("avg", "No value")),
    (pd.DataFrame({"team": ["SecOps Team"]}), ("team", "SecOps Team")),
    (pd.DataFrame({"ok": [True]}), ("ok", "True")),
])
def test_single_value(df, expected):
    assert ask_data.single_value(df) == expected


@pytest.mark.parametrize("df,expected", [
    (pd.DataFrame({"assigned_team": ["Cloud Ops"], "count": [8]}), ("Cloud Ops", "8")),
    (pd.DataFrame({"count": [8], "assigned_team": ["Cloud Ops"]}), ("Cloud Ops", "8")),   # either order
    (pd.DataFrame({"priority": ["P1 - Critical"], "avg_mins": [177.24]}), ("P1 - Critical", "177.24")),
    (pd.DataFrame({"team": ["Cloud Ops"], "avg": [None]}, dtype=object), ("Cloud Ops", "No value")),
])
def test_single_value_one_row_label_and_number(df, expected):
    assert ask_data.single_value(df) == expected


@pytest.mark.parametrize("df", [
    pd.DataFrame({"count": [1, 2]}),                              # 2 rows
    pd.DataFrame({"team": ["A", "B"], "count": [1, 2]}),          # 2 rows
    pd.DataFrame({"count": []}),                                  # no rows
    pd.DataFrame({"a": ["x"], "b": ["y"]}),                       # two text columns
    pd.DataFrame({"a": [1], "b": [2]}),                           # two numbers
    pd.DataFrame({"team": ["A"], "ok": [True]}),                  # bool isn't a number
    pd.DataFrame({"t": ["A"], "n": [1], "m": [2]}),               # three columns
])
def test_single_value_none_for_other_shapes(df):
    assert ask_data.single_value(df) is None


@pytest.mark.parametrize("df,expected", [
    (pd.DataFrame({"team": ["A", "B"], "count": [1, 2]}), True),
    (pd.DataFrame({"team": ["A"], "count": [1]}), False),         # one bar: no chart
    (pd.DataFrame({"team": [], "count": []}, dtype=int), False),
    (pd.DataFrame({"team": ["A", "B"], "label": ["x", "y"]}), False),
    (pd.DataFrame({"t": ["A", "B"], "n": [1, 2], "m": [3, 4]}), False),
])
def test_should_chart_only_for_two_or_more_rows(df, expected):
    assert ask_data.should_chart(df) is expected


def test_label_and_number_from_real_group_query(patch_db):
    # What the LLM generates for "How many breached tickets does <team> have?"
    df = run_query("SELECT assigned_team, COUNT(*) AS count FROM tickets "
                   "WHERE assigned_team = 'Infrastructure Team' AND resolution_sla_status = 'Breached' "
                   "GROUP BY assigned_team")
    assert ask_data.single_value(df) == ("Infrastructure Team", "1")
    assert not ask_data.should_chart(df)


def test_single_value_on_real_count_query(patch_db):
    # pandas returns numpy ints here, not Python ints
    df = run_query("SELECT COUNT(*) AS count FROM tickets")
    assert ask_data.single_value(df) == ("count", "8")
