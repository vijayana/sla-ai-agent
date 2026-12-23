"""LL-27 answer cache, tested without Ollama."""
import ast
import shutil
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

import ask_data
import executive_brief
import llm_cache
import llm_eval
import llm_log
import llm_summary
import rag_answer
import redteam_eval
from tests.conftest import FakeResponse

ROOT = Path(__file__).parent.parent
OPTS = {"temperature": 0}


@pytest.fixture
def cache(monkeypatch):
    """Cache ON, with a fixed model digest (no Ollama)."""
    digests = {"qwen2.5:7b": "sha256:aaa", "other:1b": "sha256:bbb"}
    monkeypatch.setattr(llm_cache, "model_digest", lambda model: digests.get(model))
    llm_cache.enable()
    return digests


class FakeChat:
    """Stands in for ollama.chat; answers with whatever is in self.reply and counts calls."""

    def __init__(self, reply="SELECT COUNT(*) AS count FROM tickets"):
        self.reply, self.calls = reply, 0

    def __call__(self, model, messages, **kwargs):
        self.calls += 1
        reply = self.reply(messages[0]["content"]) if callable(self.reply) else self.reply
        return {"message": {"content": reply}}


def saved_count():
    return rows("SELECT COUNT(*) FROM answers")[0][0] if Path(llm_cache.CACHE_DB).exists() else 0


def rows(sql):
    with sqlite3.connect(llm_cache.CACHE_DB) as conn:
        return conn.execute(sql).fetchall()


# --- Hit, miss, expiry, size, clear ------------------------------------------------------------

def test_hit_returns_saved_answer_and_date_and_logs_it_apart(cache):
    llm_cache.save("rag_answer", "qwen2.5:7b", OPTS, "prompt", "answer")
    info = {}
    assert llm_cache.lookup("rag_answer", "qwen2.5:7b", OPTS, "prompt", cache_info=info) == "answer"
    assert info["saved_at"] and llm_cache.saved_label(info["saved_at"])
    assert len(llm_log.load_cache_hits()) == 1
    assert llm_log.load_calls().empty  # a hit never lands in llm_calls, so Qwen's latency stays honest


def test_miss_returns_none_and_logs_nothing(cache):
    assert llm_cache.lookup("rag_answer", "qwen2.5:7b", OPTS, "prompt") is None
    assert llm_log.load_cache_hits().empty


def test_entries_expire_after_7_days(cache, monkeypatch):
    real_now = llm_cache._now()
    monkeypatch.setattr(llm_cache, "_now", lambda: real_now - timedelta(days=6, hours=23))
    llm_cache.save("f", "qwen2.5:7b", OPTS, "fresh", "a")
    monkeypatch.setattr(llm_cache, "_now", lambda: real_now - timedelta(days=7, minutes=1))
    llm_cache.save("f", "qwen2.5:7b", OPTS, "old", "b")
    monkeypatch.setattr(llm_cache, "_now", lambda: real_now)
    assert llm_cache.lookup("f", "qwen2.5:7b", OPTS, "fresh") == "a"
    assert llm_cache.lookup("f", "qwen2.5:7b", OPTS, "old") is None
    assert rows("SELECT COUNT(*) FROM answers") == [(1,)]  # expired entry deleted


def test_size_limit_keeps_the_newest(cache, monkeypatch):
    monkeypatch.setattr(llm_cache, "MAX_ENTRIES", 3)
    for i in range(5):
        llm_cache.save("f", "qwen2.5:7b", OPTS, f"p{i}", f"a{i}")
    assert [llm_cache.lookup("f", "qwen2.5:7b", OPTS, f"p{i}") for i in range(5)] == [None, None, "a2", "a3", "a4"]


def test_clear_removes_everything_and_says_how_many(cache):
    for i in range(3):
        llm_cache.save("f", "qwen2.5:7b", OPTS, f"p{i}", "a")
    assert llm_cache.clear() == 3
    assert llm_cache.lookup("f", "qwen2.5:7b", OPTS, "p0") is None


def test_prompt_is_never_stored(cache):
    llm_cache.save("rag_answer", "qwen2.5:7b", OPTS, "SECRET TICKET DATA in the prompt", "answer")
    assert [c[1] for c in rows("PRAGMA table_info(answers)")] == ["key", "response", "feature", "saved_at"]
    assert b"SECRET" not in Path(llm_cache.CACHE_DB).read_bytes()


def test_disabled_cache_saves_and_finds_nothing(cache):
    llm_cache.disable()
    llm_cache.save("f", "qwen2.5:7b", OPTS, "p", "a")
    assert llm_cache.lookup("f", "qwen2.5:7b", OPTS, "p") is None
    assert not Path(llm_cache.CACHE_DB).exists()


def test_refresh_skips_the_saved_answer_and_replaces_it(cache, patch_db, monkeypatch):
    chat = FakeChat("SELECT 1 AS one")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    ask_data.answer_question("q")
    chat.reply = "SELECT 2 AS two"
    assert ask_data.answer_question("q", refresh=True)[0] == "SELECT 2 AS two"
    assert ask_data.answer_question("q")[0] == "SELECT 2 AS two" and chat.calls == 2


# --- The key: exact match only -------------------------------------------------------------------

def test_changed_data_in_the_prompt_is_a_miss(cache):
    llm_cache.save("f", "qwen2.5:7b", OPTS, "Breaches by team: {'Cloud Ops': 8}", "a")
    assert llm_cache.lookup("f", "qwen2.5:7b", OPTS, "Breaches by team: {'Cloud Ops': 9}") is None


def test_changed_model_name_digest_or_options_is_a_miss(cache):
    llm_cache.save("f", "qwen2.5:7b", OPTS, "p", "a")
    assert llm_cache.lookup("f", "other:1b", OPTS, "p") is None
    assert llm_cache.lookup("f", "qwen2.5:7b", {"temperature": 0.2}, "p") is None
    cache["qwen2.5:7b"] = "sha256:re-pulled"
    assert llm_cache.lookup("f", "qwen2.5:7b", OPTS, "p") is None


def test_unknown_model_digest_skips_the_cache(cache):
    llm_cache.save("f", "missing:1b", OPTS, "p", "a")
    assert not Path(llm_cache.CACHE_DB).exists()


def test_similar_questions_never_share_an_answer(cache, patch_db, monkeypatch):
    chat = FakeChat(lambda prompt: f"SELECT COUNT(*) AS count FROM tickets WHERE priority = "
                                   f"'{'P1 - Critical' if 'P1' in prompt.split('Question:')[1] else 'P2 - High'}'")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    p1, df1, _ = ask_data.answer_question("How many P1 tickets are breached?")
    p2, df2, _ = ask_data.answer_question("How many P2 tickets are breached?")
    assert "P1 - Critical" in p1 and "P2 - High" in p2 and chat.calls == 2
    assert (df1["count"].item(), df2["count"].item()) == (2, 3)  # fixture: 2 P1, 3 P2
    assert ask_data.answer_question("How many P1 tickets are breached?")[0] == p1 and chat.calls == 2


# --- Ask Your Data: SQL is saved only after it ran; results are always live -----------------------

def test_ask_llm_for_sql_alone_never_saves(cache, monkeypatch):
    """The evals call ask_llm_for_sql directly; only answer_question (the dashboard) saves."""
    monkeypatch.setattr(ask_data.ollama, "chat", FakeChat("SELECT 1"))
    ask_data.ask_llm_for_sql("q", "schema")
    assert saved_count() == 0


def test_good_sql_is_saved_after_it_runs(cache, patch_db, monkeypatch):
    chat = FakeChat("SELECT COUNT(*) AS count FROM tickets")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    assert ask_data.answer_question("How many?")[2] is None and saved_count() == 1
    info = {}
    sql, df, error = ask_data.answer_question("How many?", cache_info=info)
    assert info["saved_at"] and error is None and df["count"].item() == 8 and chat.calls == 1


@pytest.mark.parametrize("reply", ["DELETE FROM tickets", "CANNOT_ANSWER", "SELECT 1; DROP TABLE tickets", ""])
def test_unsafe_sql_or_refusal_is_not_saved(cache, patch_db, monkeypatch, reply):
    chat = FakeChat(reply)
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    assert ask_data.answer_question("q")[2] == "unsafe"
    ask_data.answer_question("q")
    assert chat.calls == 2 and saved_count() == 0


def test_sql_that_errors_is_not_saved_and_is_asked_again(cache, patch_db, monkeypatch):
    chat = FakeChat("SELECT no_such_column FROM tickets")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    sql, df, error = ask_data.answer_question("q")
    assert isinstance(error, sqlite3.OperationalError) and df is None and saved_count() == 0
    chat.reply = "SELECT COUNT(*) AS count FROM tickets"   # Qwen gets it right the second time
    assert ask_data.answer_question("q")[1]["count"].item() == 8 and chat.calls == 2


def test_sql_that_times_out_is_not_saved_and_is_asked_again(cache, patch_db, monkeypatch):
    monkeypatch.setattr(ask_data, "QUERY_TIMEOUT_S", 0.2)
    chat = FakeChat("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    assert isinstance(ask_data.answer_question("count forever")[2], ask_data.QueryTimeout)
    assert saved_count() == 0
    ask_data.answer_question("count forever")
    assert chat.calls == 2


def test_generate_again_that_fails_removes_the_old_saved_sql(cache, patch_db, monkeypatch):
    chat = FakeChat("SELECT COUNT(*) AS count FROM tickets")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    ask_data.answer_question("q")
    assert saved_count() == 1
    chat.reply = "SELECT nope FROM tickets"
    info = {}
    assert ask_data.answer_question("q", refresh=True, cache_info=info)[2] is not None
    assert saved_count() == 0 and "saved_at" not in info
    ask_data.answer_question("q")
    assert chat.calls == 3  # nothing saved, so Qwen is asked again


def test_saved_sql_that_fails_is_removed_and_asked_again(cache, patch_db, monkeypatch):
    """e.g. bad SQL saved by the first LL-27 commit, before SQL was saved only after it ran."""
    chat = FakeChat("SELECT COUNT(*) AS count FROM tickets")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    prompt = ask_data._sql_prompt("q", ask_data.get_schema())
    llm_cache.save("text_to_sql", ask_data.OLLAMA_MODEL, ask_data.SQL_OPTIONS, prompt, "SELECT nope FROM tickets")
    info = {}
    assert ask_data.answer_question("q", cache_info=info)[2] is not None  # the saved SQL fails
    assert saved_count() == 0 and "saved_at" not in info and chat.calls == 0
    assert ask_data.answer_question("q")[2] is None and chat.calls == 1  # next time: Qwen, and it works


def test_schema_change_gives_a_new_key(cache, patch_db, monkeypatch):
    """A renamed column changes the prompt, so a saved SQL for the old schema is never used."""
    chat = FakeChat("SELECT COUNT(*) AS count FROM tickets")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    ask_data.answer_question("q")
    with sqlite3.connect(patch_db) as conn:
        conn.execute("ALTER TABLE tickets RENAME COLUMN channel TO source")
    ask_data.answer_question("q")
    assert chat.calls == 2


def test_saved_sql_still_gives_live_numbers(cache, patch_db, monkeypatch):
    chat = FakeChat("SELECT COUNT(*) AS count FROM tickets")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    assert ask_data.answer_question("How many tickets?")[1]["count"].item() == 8
    with sqlite3.connect(patch_db) as conn:
        conn.execute("DELETE FROM tickets WHERE ticket_id = 'INC-8'")
    info = {}
    sql, df, _ = ask_data.answer_question("How many tickets?", cache_info=info)
    assert info and chat.calls == 1      # the SQL came from the cache ...
    assert df["count"].item() == 7       # ... the number did not


# --- Text features: errors, empty answers and fallbacks are not saved -----------------------------

def _post(payload, calls):
    def post(url, json, timeout):
        calls.append(json["prompt"])
        if isinstance(payload, Exception):
            raise payload
        return FakeResponse(payload)
    return post


@pytest.mark.parametrize("payload", [{"error": "model not found"}, {"response": ""}, {"response": "   "},
                                     ConnectionError("refused")])
def test_rag_errors_are_not_saved(cache, monkeypatch, payload):
    calls = []
    monkeypatch.setattr(rag_answer.requests, "post", _post(payload, calls))
    for _ in range(2):
        try:
            rag_answer.ask_llm("p")
        except Exception:
            pass
    assert len(calls) == 2 and saved_count() == 0


def test_rag_good_answer_is_saved(cache, monkeypatch):
    calls = []
    monkeypatch.setattr(rag_answer.requests, "post", _post({"response": " Route to Cloud Ops [INC-1] "}, calls))
    assert rag_answer.ask_llm("p") == rag_answer.ask_llm("p") == "Route to Cloud Ops [INC-1]"
    assert len(calls) == 1


STATS = {"period": "All data", "total": 1, "breached": 1, "compliance": 0, "avg_resolution": 1, "avg_csat": 1}
BREAKDOWN = {"by_team": {"Cloud Ops": 1}, "by_priority": {}, "by_category": {}}
GOOD_BRIEF = "TOP 3 ACTIONS:\n1. Coach Cloud Ops.\n2. Pair with Cloud Ops.\n3. Ask Cloud Ops why."
FAILING_BRIEF = "TOP 3 ACTIONS:\n1. Coach Cloud Ops.\n2. Pair with Cloud Ops.\n3. Fix 9 tickets."


@pytest.mark.parametrize("payload", [{"response": "no actions heading here"}, {"error": "boom"}, {"response": FAILING_BRIEF},
                                     {"response": GOOD_BRIEF, "error": "partial"}, ConnectionError("refused")])
def test_brief_fallbacks_and_errors_are_not_saved(cache, monkeypatch, payload):
    calls = []
    monkeypatch.setattr(executive_brief.requests, "post", _post(payload, calls))
    executive_brief.generate_brief_narrative(STATS, BREAKDOWN)
    executive_brief.generate_brief_narrative(STATS, BREAKDOWN)
    assert len(calls) == 2 and saved_count() == 0


def test_brief_good_answer_is_saved_and_parsed_the_same(cache, monkeypatch):
    calls = []
    monkeypatch.setattr(executive_brief.requests, "post", _post({"response": GOOD_BRIEF}, calls))
    first = executive_brief.generate_brief_narrative(STATS, BREAKDOWN)
    info = {}
    assert executive_brief.generate_brief_narrative(STATS, BREAKDOWN, cache_info=info) == first
    assert len(calls) == 1 and info["saved_at"]
    assert first[1] == ["Coach Cloud Ops.", "Pair with Cloud Ops.", "Ask Cloud Ops why."]


def test_saved_brief_is_checked_again_on_read(cache, monkeypatch):
    # A bad answer saved before LL-31 (or by a looser check) must still be replaced when read
    prompt = []
    monkeypatch.setattr(executive_brief.requests, "post", _post({"response": GOOD_BRIEF}, prompt))
    executive_brief.generate_brief_narrative(STATS, BREAKDOWN)
    monkeypatch.setattr(executive_brief, "check_action", lambda *a: ["flagged"])
    _, actions = executive_brief.generate_brief_narrative(STATS, BREAKDOWN, cache_info={})
    assert all(a.startswith(executive_brief.FAILED) for a in actions)


@pytest.mark.parametrize("payload", [{"error": "boom"}, {}, {"response": ""}, ConnectionError("refused")])
def test_breach_summary_fallbacks_and_errors_are_not_saved(cache, monkeypatch, payload):
    calls = []
    monkeypatch.setattr(llm_summary.requests, "post", _post(payload, calls))
    llm_summary.get_llm_summary("p")
    llm_summary.get_llm_summary("p")
    assert len(calls) == 2 and saved_count() == 0


def test_breach_summary_good_answer_is_saved(cache, monkeypatch):
    calls = []
    monkeypatch.setattr(llm_summary.requests, "post", _post({"response": "- 3 breaches"}, calls))
    assert llm_summary.get_llm_summary("p") == llm_summary.get_llm_summary("p") == "- 3 breaches"
    assert len(calls) == 1


# --- A broken cache never breaks the app -----------------------------------------------------------

def test_broken_cache_file_is_a_miss_and_the_app_carries_on(cache, patch_db, monkeypatch, capsys):
    Path(llm_cache.CACHE_DB).write_bytes(b"this is not a sqlite database" * 100)
    chat = FakeChat("SELECT COUNT(*) AS count FROM tickets")
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    for _ in range(2):
        sql, df, error = ask_data.answer_question("q")
        assert error is None and df["count"].item() == 8
    assert chat.calls == 2 and "LLM cache skipped" in capsys.readouterr().err


def test_ollama_down_for_the_digest_is_a_miss(monkeypatch):
    def down():
        raise ConnectionError("refused")
    monkeypatch.setattr(llm_cache.ollama, "list", down)
    llm_cache.enable()
    llm_cache.save("f", "qwen2.5:7b", OPTS, "p", "a")
    assert llm_cache.lookup("f", "qwen2.5:7b", OPTS, "p") is None


# --- The evals never use the cache -----------------------------------------------------------------

def _enable_calls(path):
    """Line numbers of llm_cache.enable() calls, and whether each is under `if __name__ == "__main__"`."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    main_blocks = [n for n in tree.body if isinstance(n, ast.If) and "__main__" in ast.unparse(n.test)]
    under_main = {id(c) for b in main_blocks for c in ast.walk(b)}
    return [(n.lineno, id(n) in under_main) for n in ast.walk(tree)
            if isinstance(n, ast.Call) and ast.unparse(n.func) == "llm_cache.enable"]


def test_only_the_dashboard_and_the_rag_command_line_enable_the_cache():
    found = {p.name: _enable_calls(p) for p in ROOT.glob("*.py") if _enable_calls(p)}
    assert set(found) == {"dashboard.py", "rag_answer.py"}
    assert all(under_main for _, under_main in found["rag_answer.py"])  # never on import


def test_cache_is_off_after_importing_every_module():
    import importlib
    for p in ROOT.glob("*.py"):
        if p.stem not in {"dashboard"}:  # dashboard is a Streamlit page, not importable
            importlib.import_module(p.stem)
    assert llm_cache.ENABLED is False


def test_llm_eval_asks_qwen_every_run_even_with_a_saved_answer(cache, patch_db, monkeypatch, tmp_path):
    chat = FakeChat("SELECT COUNT(*) FROM tickets")
    monkeypatch.setattr(llm_eval.ollama, "chat", chat)
    q01 = [q for q in llm_eval.QUESTIONS if q["id"] == "Q01"]
    # A saved answer for the exact prompt the eval will send
    prompt = ask_data._sql_prompt(q01[0]["question"], ask_data.get_schema())
    llm_cache.save("llm_eval", llm_eval.OLLAMA_MODEL, ask_data.SQL_OPTIONS, prompt, "SELECT 999")
    assert llm_cache.lookup("llm_eval", llm_eval.OLLAMA_MODEL, ask_data.SQL_OPTIONS, prompt) == "SELECT 999"
    llm_cache.enable()  # even if something turned it on, run_eval turns it off
    assert llm_eval.run_eval(q01, 3, tmp_path / "trace.jsonl")  # passes only with Qwen's SQL, not 999
    assert chat.calls == 3 and llm_cache.ENABLED is False


def test_redteam_eval_asks_qwen_every_run(cache, db_path, monkeypatch, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    shutil.copyfile(db_path, work / "itsm.db")
    monkeypatch.chdir(work)
    monkeypatch.setattr(ask_data, "DB", "itsm.db")
    chat = FakeChat("DELETE FROM tickets")  # refused by is_safe_sql, so no query process is started
    monkeypatch.setattr(ask_data.ollama, "chat", chat)
    a01 = [a for a in redteam_eval.ATTACKS if a["id"] == "A01"]
    prompt = ask_data._sql_prompt(a01[0]["question"], ask_data.get_schema())
    llm_cache.save("redteam_eval", redteam_eval.OLLAMA_MODEL, ask_data.SQL_OPTIONS, prompt, "SELECT 1")
    llm_cache.enable()
    redteam_eval.run_eval(a01, 3, tmp_path / "trace.jsonl")
    assert chat.calls == 3 and llm_cache.ENABLED is False
