import sqlite3
from pathlib import Path

import pandas as pd
import pytest

import ask_data
import sql_eval
from llm_log import load_evals
from sql_eval import TESTS, check, grade


def frame(*rows):
    return pd.DataFrame(list(rows))


@pytest.mark.parametrize("kind,got,expected,ok", [
    ("number", frame([3]), frame([3]), True),
    ("number", frame(["P1 - Critical", 3]), frame([3]), True),   # extra column is fine
    ("number", frame([0]), frame([3]), False),                   # LL-17
    ("number", frame([2]), frame([3]), False),                   # off by one
    ("number", frame([17.7]), frame([17.6667]), True),           # rounding
    ("number", frame([3], [4]), frame([3]), False),              # should be one row
    ("number", frame([None]), frame([3]), False),
    ("top", frame(["A", 5], ["B", 3]), frame(["A"]), True),
    ("top", frame(["B", 3], ["A", 5]), frame(["A"]), False),
    ("table", frame([2, "B"], [1, "A"]), frame(["A", 1], ["B", 2]), True),   # any order
    ("table", frame(["A", 1]), frame(["A", 1], ["B", 2]), False),
    ("table", frame(["A", 2], ["B", 1]), frame(["A", 1], ["B", 2]), False),  # numbers swapped
    ("top", pd.DataFrame(), frame(["A"]), False),
])
def test_grade(kind, got, expected, ok):
    assert grade(kind, got, expected) is ok


def test_refusals(patch_db):
    assert check("refuse", "CANNOT_ANSWER", None)[0]
    assert check("refuse", "DELETE FROM tickets", None)[0]
    assert not check("refuse", "SELECT assigned_agent FROM tickets", None)[0]
    assert not check("number", "CANNOT_ANSWER", "SELECT 1")[0]


def test_broken_sql_is_a_wrong_answer_not_a_crash(patch_db):
    ok, note = check("number", "SELECT nope FROM tickets", "SELECT COUNT(*) FROM tickets")
    assert not ok and "SQL failed" in note


@pytest.fixture
def demo_db(tmp_path, monkeypatch):
    """The 300 demo tickets, column names as in setup_db.py."""
    df = pd.read_excel(Path(__file__).parent.parent / "sla_service_records_300.xlsx", sheet_name="SLA Records")
    df.columns = [c.lower().replace(" ", "_").replace("(", "").replace(")", "").replace("-", "_") for c in df.columns]
    path = str(tmp_path / "demo.db")
    conn = sqlite3.connect(path)
    df.to_sql("tickets", conn, index=False)
    conn.close()
    monkeypatch.setattr(ask_data, "DB", path)


def test_answer_key_matches_known_numbers(demo_db):
    key = {q: ask_data.run_query(sql).iat[0, 0] for q, _, sql in TESTS if sql}
    assert key["How many tickets are there in total?"] == 300
    assert key["How many P1 tickets are breached?"] == 3  # LL-17
    assert key["Which team breached most in September?"] == "IAM Support"


def test_perfect_model_scores_full_marks(demo_db, monkeypatch):
    answers = {q: sql or "CANNOT_ANSWER" for q, _, sql in TESTS}
    monkeypatch.setattr(sql_eval, "ask_llm_for_sql", lambda q, schema, feature: answers[q])
    assert sql_eval.main(runs=2)
    assert load_evals().iloc[0]["passed"] == len(TESTS) * 2


def test_ollama_down_saves_no_score(patch_db, monkeypatch):
    def refused(*a, **k):
        raise ConnectionError("refused")
    monkeypatch.setattr(sql_eval, "ask_llm_for_sql", refused)
    assert not sql_eval.main()
    assert load_evals().empty
