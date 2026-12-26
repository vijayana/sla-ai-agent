import sqlite3

import pytest

import ask_data
import executive_brief
import llm_log
import rag_answer
from llm_log import LLMCall, load_calls, load_evals, log_eval, summarize


class Reply:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


def refused(*a, **k):
    raise ConnectionError("refused")


def test_success_is_logged(monkeypatch):
    payload = {"response": "hi", "prompt_eval_count": 12, "eval_count": 3}
    monkeypatch.setattr(rag_answer.requests, "post", lambda *a, **k: Reply(payload))
    assert rag_answer.ask_llm("p") == "hi"
    row = load_calls().iloc[0]
    assert (row["feature"], row["ok"], row["prompt_tokens"], row["output_tokens"]) == ("rag_answer", 1, 12, 3)
    assert row["latency_ms"] >= 0 and row["error"] is None


def test_failure_hidden_by_fallback_is_logged(monkeypatch):
    monkeypatch.setattr(executive_brief.requests, "post", refused)
    stats = {"period": "All data", "total": 1, "breached": 1, "compliance": 0, "avg_resolution": 1, "avg_csat": 5}
    summary, _ = executive_brief.generate_brief_narrative(stats, {"by_team": {}, "by_priority": {}, "by_category": {}})
    assert "1 breached the resolution SLA, 0% compliance" in summary  # user still gets the fallback
    row = load_calls().iloc[0]
    assert row["ok"] == 0 and "refused" in row["error"]


@pytest.mark.parametrize("payload,error", [
    ({"error": "model 'x' not found"}, "model 'x' not found"),
    ({"response": "  "}, "Empty response"),
])
def test_bad_reply_without_exception_counts_as_failure(monkeypatch, payload, error):
    monkeypatch.setattr(executive_brief.requests, "post", lambda *a, **k: Reply(payload))
    stats = {"period": "All data", "total": 1, "breached": 1, "compliance": 0, "avg_resolution": 1, "avg_csat": 5}
    executive_brief.generate_brief_narrative(stats, {"by_team": {}, "by_priority": {}, "by_category": {}})
    row = load_calls().iloc[0]
    assert (row["ok"], row["error"]) == (0, error)


def test_real_ollama_response_type(patch_db, monkeypatch):
    from ollama import ChatResponse, Message
    res = ChatResponse(message=Message(role="assistant", content="SELECT 1"), prompt_eval_count=9, eval_count=4)
    monkeypatch.setattr(ask_data.ollama, "chat", lambda **k: res)
    assert ask_data.ask_llm_for_sql("q", "s") == "SELECT 1"
    row = load_calls().iloc[0]
    assert (row["feature"], row["ok"], row["output_tokens"]) == ("text_to_sql", 1, 4)


def test_exception_is_passed_on():
    with pytest.raises(ConnectionError):
        with LLMCall("x", "m", "p"):
            refused()


def test_app_survives_unwritable_log(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_log, "LOG_DB", str(tmp_path / "missing" / "log.db"))
    with pytest.raises(sqlite3.OperationalError):
        sqlite3.connect(llm_log.LOG_DB)
    monkeypatch.setattr(rag_answer.requests, "post", lambda *a, **k: Reply({"response": "hi"}))
    assert rag_answer.ask_llm("p") == "hi"


def test_empty_log_loads():
    assert load_calls().empty and load_evals().empty


def test_summary_ignores_failed_calls_in_latency():
    for ms, ok in [(1000, 1), (3000, 1), (5, 0), (5, 0)]:
        llm_log._insert("llm_calls", {"feature": "f", "latency_ms": ms, "ok": ok, "output_tokens": 5 if ok else None})
    row = summarize(load_calls()).iloc[0]
    assert (row["Calls"], row["Error %"], row["Median secs"]) == (4, 50.0, 2.0)


def test_eval_run_is_saved():
    log_eval("m", 15, 16, ["q1"])
    row = load_evals().iloc[0]
    assert (row["passed"], row["total"], row["failed_questions"]) == (15, 16, "q1")


def test_response_time_leaves_out_only_calls_that_never_reached_ollama():
    # A real reply always has a token count. 0 ms without one came from a fake reply (LL-33)
    for ms, tokens in [(0, None), (0, None), (0, None), (20, 3), (2000, 9)]:
        llm_log._insert("llm_calls", {"feature": "f", "latency_ms": ms, "ok": 1, "output_tokens": tokens})
    calls = load_calls()
    assert llm_log.response_seconds(calls).tolist() == [0.02, 2.0]  # a fast real call stays
    row = summarize(calls).iloc[0]
    assert (row["Calls"], row["Median secs"]) == (5, 1.0)
