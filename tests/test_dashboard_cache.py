"""The Ask Your Data tab with the cache ON, driven through Streamlit's AppTest (no Ollama)."""
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import ask_data
import llm_cache
from tests.test_llm_cache import FakeChat, saved_count

ROOT = Path(__file__).parent.parent


@pytest.fixture
def app(db_path, monkeypatch, tmp_path):
    """The real dashboard, on the fixture DB, with a fake Qwen."""
    work = tmp_path / "work"
    work.mkdir()
    shutil.copyfile(db_path, work / "itsm.db")
    monkeypatch.chdir(work)  # dashboard.load_data reads ./itsm.db
    monkeypatch.setattr(ask_data, "DB", "itsm.db")
    monkeypatch.setattr(llm_cache, "model_digest", lambda model: "sha256:aaa")
    chat = FakeChat()
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=30)
    at.run()
    assert not at.exception and llm_cache.ENABLED  # the dashboard turns the cache on
    return at, chat


def ask(at, question="How many tickets?"):
    at.text_input(key="ask_q").input(question)
    at.button(key="ask_btn").click()
    at.run()
    assert not at.exception


def texts(elements):
    return " | ".join(str(e.value) for e in elements)


def test_sql_that_fails_is_not_saved_and_qwen_is_asked_again(app):
    at, chat = app
    chat.reply = "SELECT no_such_column FROM tickets"
    ask(at)
    assert "SQL failed" in texts(at.error) and saved_count() == 0
    ask(at)
    assert chat.calls == 2 and "Saved answer from" not in texts(at.caption)


def test_sql_that_times_out_is_not_saved(app, monkeypatch):
    at, chat = app
    monkeypatch.setattr(ask_data, "QUERY_TIMEOUT_S", 0.2)
    chat.reply = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c"
    ask(at)
    assert "stopped after 0.2 seconds" in texts(at.warning) and saved_count() == 0
    ask(at)
    assert chat.calls == 2


def test_good_sql_is_reused_and_generate_again_that_fails_removes_it(app):
    at, chat = app
    chat.reply = "SELECT COUNT(*) AS count FROM tickets"
    ask(at)
    assert [m.value for m in at.metric if m.label == "count"] == ["8"] and saved_count() == 1
    ask(at)
    assert chat.calls == 1 and "Saved answer from" in texts(at.caption)

    chat.reply = "SELECT nope FROM tickets"
    at.button(key="ask_again_btn").click()
    at.run()
    assert chat.calls == 2 and "SQL failed" in texts(at.error) and saved_count() == 0
    ask(at)
    assert chat.calls == 3  # nothing saved any more, so Qwen is asked again
