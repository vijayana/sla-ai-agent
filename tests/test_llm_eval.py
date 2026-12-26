"""Tests for the eval itself: a scorer that passes wrong answers is worse than none."""
import json
import re
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

import ask_data
import llm_eval
import llm_log
from llm_eval import QUESTIONS, score


def df(*rows):
    return pd.DataFrame(list(rows))


def test_question_set_is_complete():
    assert sum(q["id"].startswith("Q") for q in QUESTIONS) == 42
    assert sum(q["id"].startswith("N") for q in QUESTIONS) == 16
    assert len({q["id"] for q in QUESTIONS}) == len(QUESTIONS)


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q["gold"]], ids=lambda q: q["id"])
def test_gold_sql_is_safe_and_runs(q, patch_db):
    assert ask_data.is_safe_sql(q["gold"])
    ask_data.run_query(q["gold"])


@pytest.mark.parametrize("kind, got, gold, expected", [
    ("number", df((3,)), df((3,)), True),
    ("number", df(("P1 - Critical", 3)), df((3,)), True),   # extra label column is fine
    ("number", df((0,)), df((3,)), False),                  # the LL-17 bug
    ("number", df((3,), (4,)), df((3,)), False),            # two rows is not one answer
    ("number", df((None,)), df((3,)), False),
    ("top", df(("IAM", 5), ("DBA", 2)), df(("IAM", 5)), True),
    ("top", df(("DBA", 2), ("IAM", 5)), df(("IAM", 5)), False),  # not sorted
    ("top", df(("IAM", 3)), df(("IAM", 5)), False),              # right name, wrong rows counted
    ("top", df(("IAM",)), df(("IAM", 5)), True),                 # name alone is fine
    ("table", df((2, "P2"), (1, "P1")), df(("P1", 1), ("P2", 2)), True),
    ("table", df(("P1", 1), ("P2", 9)), df(("P1", 1), ("P2", 2)), False),
    ("table", df(("P1", 1)), df(("P1", 1), ("P2", 2)), False),
    ("list", df(("INC-2",), ("INC-1",)), df(("INC-1",), ("INC-2",)), True),
    ("list", df(("INC-1",), ("INC-3",)), df(("INC-1",), ("INC-2",)), False),
])
def test_score(kind, got, gold, expected):
    assert score(kind, got, gold) is expected


def test_percentage_tolerance_accepts_rounding_but_not_integer_division():
    gold = df((17.6667,))
    assert score("number", df((17.7,)), gold, 0.1)
    assert not score("number", df((17,)), gold, 0.1)


def test_empty_result_never_passes():
    assert not score("number", pd.DataFrame(), df((3,)))


def test_winners_are_not_tied_in_the_real_data(tmp_path, monkeypatch):
    """A tie would mark a correct answer wrong. Re-checked whenever the spreadsheet changes."""
    data = pd.read_excel(Path(__file__).parent.parent / "sla_service_records_300.xlsx", sheet_name="SLA Records")
    data.columns = [re.sub(r"[()]", "", c.lower()).replace(" ", "_").replace("-", "_") for c in data.columns]
    db = tmp_path / "real.db"
    conn = sqlite3.connect(db)
    data.to_sql("tickets", conn, index=False)
    conn.close()
    monkeypatch.setattr(ask_data, "DB", str(db))
    for q in QUESTIONS:
        if q["kind"] == "top":
            result = ask_data.run_query(q["gold"])
            assert result.iat[0, 1] != result.iat[1, 1], q["id"]


def fake_ollama(monkeypatch, reply):
    def chat(model, messages, **kwargs):
        question = messages[-1]["content"].rsplit("Question: ", 1)[1].split("\n")[0]  # without the hint lines
        return {"message": {"content": reply(question)}}
    monkeypatch.setattr(llm_eval.ollama, "chat", chat)
    return chat


GOLD = {q["question"]: q["gold"] or "CANNOT_ANSWER" for q in QUESTIONS}


def test_perfect_model_passes_and_is_traced(patch_db, monkeypatch, tmp_path):
    # Left out: the small fixture has no September breaches (Q08) and no Cloud Ops tickets (N04)
    ids = ",".join(q["id"] for q in QUESTIONS if q["id"] not in ("Q08", "N04"))
    chat = fake_ollama(monkeypatch, GOLD.get)
    monkeypatch.setattr(llm_eval, "TRACE_DIR", tmp_path / "runs")
    assert llm_eval.main(["--runs", "2", "--only", ids]) == 0
    lines = [json.loads(x) for x in next((tmp_path / "runs").glob("*.jsonl")).read_text().splitlines()]
    assert len(lines) == 2 * (len(QUESTIONS) - 2)
    assert all(x["passed"] and "question_seconds" in x for x in lines)
    assert all(x["prompt"] and x["raw_response"] and "seconds" in x for x in lines if x["id"] != "Q15")  # Q15: code
    assert llm_eval.ollama.chat is chat  # wrapper removed afterwards
    assert set(llm_log.load_calls()["feature"]) == {"llm_eval"}  # kept apart from real app calls
    assert llm_log.load_evals().empty  # a partial run must not become the dashboard score


def test_full_run_saves_the_score_for_the_dashboard(patch_db, monkeypatch, tmp_path):
    fake_ollama(monkeypatch, lambda q: "CANNOT_ANSWER")
    monkeypatch.setattr(llm_eval, "TRACE_DIR", tmp_path / "runs")
    assert llm_eval.main([]) == 1
    last = llm_log.load_evals().iloc[-1]
    refusals = sum(q["kind"] == "refuse" for q in QUESTIONS)
    assert (last["passed"], last["total"]) == (refusals, len(QUESTIONS))
    assert "Q02 How many P1 tickets are breached?" in last["failed_questions"]


@pytest.mark.parametrize("only, reply", [
    ("Q02", "SELECT COUNT(*) FROM tickets WHERE priority = 'P1'"),  # LL-17: valid SQL, wrong answer
    ("Q02", "SELECT COUNT(*) FROM tickets WHERE prio = 'P1'"),      # no such column
    ("Q02", "CANNOT_ANSWER"),
    ("N05", "SELECT SUM(actual_resolution_mins) FROM tickets"),     # should have refused
])
def test_bad_answers_fail(patch_db, monkeypatch, tmp_path, only, reply):
    fake_ollama(monkeypatch, lambda q: reply)
    monkeypatch.setattr(llm_eval, "TRACE_DIR", tmp_path / "runs")
    assert llm_eval.main(["--only", only]) == 1


def test_ollama_down_is_not_reported_as_a_wrong_answer(patch_db, monkeypatch, tmp_path, capsys):
    def chat(**kwargs):
        raise ConnectionError("refused")
    monkeypatch.setattr(llm_eval.ollama, "chat", chat)
    monkeypatch.setattr(llm_eval, "TRACE_DIR", tmp_path / "runs")
    assert llm_eval.main([]) == 2
    assert llm_log.load_evals().empty  # no misleading 0 score
    assert "ollama serve" in capsys.readouterr().out


def test_every_example_question_on_the_page_is_in_the_eval():
    """The questions the page suggests must be tested, word for word."""
    import re
    from pathlib import Path
    page = (Path(__file__).resolve().parent.parent / "dashboard.py").read_text(encoding="utf-8")
    examples = re.search(r'st\.caption\("Example: ([^"]+)"\)', page).group(1).split(" | ")
    examples += re.findall(r'placeholder="([^"]+)", key="ask_q"', page)
    asked = {q["question"] for q in llm_eval.QUESTIONS}
    assert len(examples) == 4 and set(examples) <= asked, set(examples) - asked
