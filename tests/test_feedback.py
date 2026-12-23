"""LL-28 feedback loop: report a wrong answer, review it, never add questions by itself (no Ollama)."""
import ast
import hashlib
from pathlib import Path

import pytest

import ask_data
import config
import feedback
import llm_cache
import llm_eval
import review_feedback
from tests.test_dashboard_cache import app, ask, texts  # noqa: F401  (app is a fixture)
from tests.test_llm_cache import FakeChat, cache, saved_count  # noqa: F401  (cache is a fixture)

ROOT = Path(__file__).parent.parent


# --- feedback.db ------------------------------------------------------------------------------------

def test_report_saves_question_sql_note_version_and_date():
    rid = feedback.report("How many P1?", "SELECT 1", "  should be 2  ", "1.0.0")
    r = feedback.get(rid)
    assert (r["question"], r["sql"], r["note"], r["version"], r["status"]) == \
        ("How many P1?", "SELECT 1", "should be 2", "1.0.0", "open")
    from datetime import datetime, timezone
    assert abs((datetime.now(timezone.utc) - datetime.fromisoformat(r["created_at"])).total_seconds()) < 60


def test_note_is_optional_and_version_defaults_to_the_app():
    r = feedback.get(feedback.report("q", "SELECT 1"))
    assert r["note"] == "" and r["version"] == config.APP_VERSION


def test_open_reports_and_mark_done():
    a, b = feedback.report("a", "SELECT 1"), feedback.report("b", "SELECT 2")
    assert [r["id"] for r in feedback.open_reports()] == [a, b]
    assert feedback.mark_done(a) and not feedback.mark_done(a) and not feedback.mark_done(999)
    assert [r["id"] for r in feedback.open_reports()] == [b]
    assert feedback.get(a)["done_at"]


def test_reporting_removes_the_answer_from_the_cache(cache, patch_db, monkeypatch):  # noqa: F811
    chat = FakeChat("SELECT COUNT(*) AS count FROM tickets")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    ask_data.answer_question("How many?")
    assert saved_count() == 1
    ask_data.forget_answer("How many?")
    assert saved_count() == 0
    ask_data.answer_question("How many?")
    assert chat.calls == 2  # Qwen is asked again


# --- review_feedback.py ----------------------------------------------------------------------------

def _entry(text):
    """The dict literal in a draft (the lines that are not comments)."""
    body = "\n".join(line for line in text.splitlines() if not line.startswith("#")).strip().rstrip(",")
    return ast.literal_eval(body)


def test_draft_is_a_valid_question_entry_with_the_next_id_and_todos():
    rid = feedback.report('Which "team" is worst?', "SELECT x\n FROM t", "wrong team", "1.0.0")
    text = review_feedback.draft(feedback.get(rid))
    entry = _entry(text)
    last_new = max(int(q["id"][1:]) for q in llm_eval.QUESTIONS if q["id"].startswith("N"))
    assert entry["id"] == f"N{last_new + 1:02d}" and entry["id"] not in {q["id"] for q in llm_eval.QUESTIONS}
    assert entry["question"] == 'Which "team" is worst?'
    assert entry["kind"] == "TODO" and entry["gold"].startswith("TODO")
    assert entry["tests"] == f"From user report #{rid}: wrong team"
    assert "public" in text and "private" in text and "SELECT x FROM t" in text


def test_a_draft_left_unfinished_cannot_pass_the_eval():
    """kind TODO makes score() raise, so a pasted draft fails loudly instead of passing quietly."""
    import pandas as pd
    df = pd.DataFrame([[1]])
    with pytest.raises(ValueError):
        llm_eval.score("TODO", df, df)


def test_review_never_edits_the_eval(capsys):
    before = hashlib.sha256((ROOT / "llm_eval.py").read_bytes()).hexdigest()
    rid = feedback.report("q", "SELECT 1", "", "1.0.0")
    assert review_feedback.main([]) == 0
    assert review_feedback.main(["--show", str(rid)]) == 0
    assert review_feedback.main(["--done", str(rid)]) == 0
    assert hashlib.sha256((ROOT / "llm_eval.py").read_bytes()).hexdigest() == before
    out = capsys.readouterr().out
    assert f"#{rid}" in out and "marked done" in out


def test_review_cli_errors_and_empty_list(capsys):
    assert review_feedback.main([]) == 0 and "No open reports" in capsys.readouterr().out
    assert review_feedback.main(["--show", "42"]) == 1
    assert review_feedback.main(["--done", "42"]) == 1


# --- Through the dashboard -------------------------------------------------------------------------

def test_report_button_saves_the_report_and_drops_the_saved_answer(app):  # noqa: F811
    at, chat = app
    assert f"Version {config.APP_VERSION}" in texts(at.caption)
    chat.reply = "SELECT COUNT(*) AS count FROM tickets"
    ask(at, "How many tickets?")
    assert saved_count() == 1 and llm_cache.ENABLED

    at.text_input(key="report_note").input("should exclude closed")
    at.button[[b.label for b in at.button].index("Report wrong answer")].click()
    at.run()
    assert not at.exception and "report #1 saved" in texts(at.success)
    [r] = feedback.open_reports()
    assert (r["question"], r["sql"], r["note"], r["version"]) == \
        ("How many tickets?", "SELECT COUNT(*) AS count FROM tickets", "should exclude closed", config.APP_VERSION)
    assert saved_count() == 0

    ask(at, "How many tickets?")
    assert chat.calls == 2 and "Saved answer from" not in texts(at.caption)
