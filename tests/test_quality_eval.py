"""Tests for quality_eval.py (no Ollama): model switch, cache off, marks never filled in, honest report."""
import csv
import re
from pathlib import Path

import pytest
import requests

import executive_brief
import llm_cache
import quality_eval
from answer_checks import _unknown_teams
from tests.conftest import FakeResponse

ROOT = Path(__file__).resolve().parent.parent
INPUTS = [("brief-all", "brief", None), ("brief-again", "brief", None)]  # RAG needs the real index


@pytest.fixture
def fake_ollama(monkeypatch, patch_db, tmp_path):
    """requests.post answers like Ollama and records the model and prompt of each call."""
    calls = []

    def post(url, json=None, **kwargs):
        calls.append(json)
        return FakeResponse({"response": "EXECUTIVE SUMMARY:\nAll fine.\nTOP 3 ACTIONS:\n1. a\n2. b\n3. c"})
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(quality_eval, "TRACE_DIR", tmp_path / "eval_runs")
    return calls


def test_each_model_reaches_the_request_and_is_put_back(fake_ollama, tmp_path):
    assert quality_eval.collect(1, tmp_path / "r.csv", models=["m-big", "m-small"], inputs=INPUTS) == 0
    assert [c["model"] for c in fake_ollama] == ["m-big", "m-big", "m-small", "m-small"]
    assert executive_brief.OLLAMA_MODEL == quality_eval.OLLAMA_MODEL


def test_cache_is_off_and_never_written(fake_ollama, tmp_path):
    llm_cache.enable()
    quality_eval.collect(2, tmp_path / "r.csv", models=["m"], inputs=INPUTS)
    assert not llm_cache.ENABLED and len(fake_ollama) == 4  # every run reached the model
    assert not Path(llm_cache.CACHE_DB).exists()            # nothing was saved


def test_a_cached_answer_stops_the_run(fake_ollama, tmp_path, monkeypatch):
    monkeypatch.setattr(llm_cache, "lookup", lambda *a, **k: a[5].update(saved_at="x") or "saved")
    with pytest.raises(RuntimeError, match="cache"):
        quality_eval.collect(1, tmp_path / "r.csv", models=["m"], inputs=INPUTS)


def test_a_fallback_answer_stops_the_run(patch_db, tmp_path, monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError("refused")
    monkeypatch.setattr(requests, "post", down)
    monkeypatch.setattr(quality_eval, "TRACE_DIR", tmp_path)
    with pytest.raises(ConnectionError, match="no LLM answer"):
        quality_eval.collect(1, tmp_path / "r.csv", models=["m"], inputs=INPUTS)


def test_csv_has_blank_marks_and_no_verdict(fake_ollama, tmp_path):
    path = tmp_path / "r.csv"
    quality_eval.collect(1, path, models=["m"], inputs=INPUTS)
    rows = quality_eval.read_rows(path)
    assert list(rows[0]) == quality_eval.COLUMNS
    assert all(r["your_mark"] == "" and r["your_note"] == "" for r in rows)
    assert all("<data>" in r["prompt"] and r["data"] for r in rows)


def test_failed_call_keeps_answers_and_the_next_run_continues(fake_ollama, tmp_path, monkeypatch):
    path, real = tmp_path / "r.csv", quality_eval.ask_one
    seen = []

    def fails_third(feature, arg, post):
        seen.append(feature)
        if len(seen) == 3:
            raise ConnectionError("timeout")
        return real(feature, arg, post)
    monkeypatch.setattr(quality_eval, "ask_one", fails_third)
    with pytest.raises(ConnectionError):
        quality_eval.collect(2, path, models=["m"], inputs=INPUTS)
    assert len(quality_eval.read_rows(path)) == 2
    assert quality_eval.collect(2, path, models=["m"], inputs=INPUTS) == 0
    rows = quality_eval.read_rows(path)
    assert [(r["id"], r["run"]) for r in rows] == [("brief-all", "1"), ("brief-all", "2"),
                                                   ("brief-again", "1"), ("brief-again", "2")]
    assert len(fake_ollama) == 4  # nothing was asked twice


def test_complete_file_is_never_overwritten(fake_ollama, tmp_path):
    path = tmp_path / "r.csv"
    quality_eval.collect(1, path, models=["m"], inputs=INPUTS)
    before, calls = path.read_bytes(), len(fake_ollama)
    assert quality_eval.collect(1, path, models=["m"], inputs=INPUTS) == 1
    assert path.read_bytes() == before and len(fake_ollama) == calls


def test_continuing_keeps_marks(fake_ollama, tmp_path):
    path = tmp_path / "r.csv"
    quality_eval.collect(1, path, models=["m"], inputs=INPUTS)
    rows = quality_eval.read_rows(path)
    rows[0].update(your_mark="wrong", your_note="n")
    quality_eval.write_rows(rows, path)
    quality_eval.collect(2, path, models=["m"], inputs=INPUTS)
    after = quality_eval.read_rows(path)
    assert len(after) == 4 and (after[0]["your_mark"], after[0]["your_note"]) == ("wrong", "n")


def keys(*typed):
    """input() that types these, then stops like Ctrl+D."""
    left = list(typed)

    def ask(_):
        if not left:
            raise EOFError
        return left.pop(0)
    return ask


def test_mark_saves_each_answer_and_continues_later(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(quality_eval.random, "shuffle", lambda x: None)
    path = tmp_path / "r.csv"
    quality_eval.write_rows([row("a", ""), row("b", ""), {**row("c", ""), "run": 2}, row("d", "")], path)
    assert quality_eval.mark(path, keys("x", "r", "", "W", "wrong team")) == 0  # x is refused, then stops
    marks = {r["id"]: (r["your_mark"], r["your_note"]) for r in quality_eval.read_rows(path)}
    assert marks == {"a": ("right", ""), "b": ("wrong", "wrong team"), "c": ("", ""), "d": ("", "")}
    assert "2 of 3 marked" in capsys.readouterr().out                           # run 2 is not asked
    quality_eval.mark(path, keys("r", ""))
    assert "3 of 3 marked" in capsys.readouterr().out


def test_mark_can_skip_go_back_and_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(quality_eval.random, "shuffle", lambda x: None)
    path = tmp_path / "r.csv"
    quality_eval.write_rows([row("a", ""), row("b", "")], path)
    quality_eval.mark(path, keys("r", "", "b", "w", "", "s"))  # a: right, back, a: wrong, skip b
    assert [r["your_mark"] for r in quality_eval.read_rows(path)] == ["wrong", ""]
    quality_eval.mark(path, keys("q"))
    assert [r["your_mark"] for r in quality_eval.read_rows(path)] == ["wrong", ""]


def test_only_shows_marked_answers_again(tmp_path):
    path = tmp_path / "r.csv"
    quality_eval.write_rows([row("a", "right"), row("b", "right")], path)
    quality_eval.mark(path, keys("w", "note"), only=["b"])
    assert [r["your_mark"] for r in quality_eval.read_rows(path)] == ["right", "wrong"]
    assert quality_eval.mark(path, keys(), only=["zzz"]) == 2


def test_mark_shows_data_but_not_the_model_or_the_verdict(tmp_path, capsys):
    path = tmp_path / "r.csv"
    bad = row("a", "", "Cloud Ops had 99 breaches.", model="secret-model")
    quality_eval.write_rows([{**bad, "data": "Breached: 53"}], path)
    quality_eval.mark(path, keys("q"))
    out = capsys.readouterr().out
    assert "Breached: 53" in out and "99 breaches" in out
    assert "secret-model" not in out and "not in the data" not in out


def test_answers_survive_saving_unchanged(tmp_path):
    path, text = tmp_path / "r.csv", '- a, "b"\n- c \u2014 53\n\n=x'
    quality_eval.write_rows([row("a", "", text)], path)
    quality_eval.mark(path, keys("r", ""))
    assert quality_eval.read_rows(path)[0]["answer"] == text


PROMPT = "<data>Breached: 53. Breaches by team: {'Cloud Ops': 8}</data>"


def row(qid, mark, answer="Cloud Ops had 8 breaches.", model="m"):
    return {"id": qid, "run": 1, "model": model, "feature": "brief", "input": "all", "data": "",
            "answer": answer, "seconds": "2", "your_mark": mark, "your_note": "", "prompt": PROMPT}


def test_report_counts_agreement(tmp_path, capsys):
    path = tmp_path / "r.csv"
    quality_eval.write_rows([
        row("pass-right", "right"),
        row("fail-wrong", "wrong", "Cloud Ops had 99 breaches."),
        row("pass-wrong", "Wrong "),                                 # case and spaces are fine
        row("fail-right", "right", "Network Team had 8."),
        row("blank", ""),
        row("typo", "yes"),
    ], path)
    assert quality_eval.report(path) == 0
    out = capsys.readouterr().out
    assert "Marked 4 of 6" in out and "Agreement: 2/4 (50%)" in out
    assert "'yes'" in out                                            # invalid mark is named, not counted
    assert "pass-wrong/m/run 1: you wrong, code pass" in out
    assert "fail-right/m/run 1: you right, code teams not in the data: Network Team" in out
    assert "blank/" not in out.split("disagree")[-1]
    assert "code pass 4/6 | you: 2/4 right | average 2.0s" in out


def test_report_counts_replaced_brief_actions(tmp_path, capsys):
    from executive_brief import FAILED
    path = tmp_path / "r.csv"
    answer = f"Summary by code.\nCoach Cloud Ops.\n{FAILED}Review Cloud Ops.\n{FAILED}Ask Cloud Ops."
    quality_eval.write_rows([row("a", "right", answer), row("b", "", "Summary.\nx\ny\nz")], path)
    quality_eval.report(path)
    assert "brief actions replaced by code: 2/6" in capsys.readouterr().out
    quality_eval.write_rows([{**row("a", "right", answer), "prompt": "EXECUTIVE SUMMARY:"}], path)
    quality_eval.report(path)
    assert "replaced" not in capsys.readouterr().out  # pre-LL-31 briefs: actions were not checked


def test_report_with_no_marks_fails(tmp_path, capsys):
    path = tmp_path / "r.csv"
    quality_eval.write_rows([row("a", ""), row("b", "maybe")], path)
    assert quality_eval.report(path) == 1
    assert "No marks yet" in capsys.readouterr().out


def test_report_without_file_says_what_to_run(tmp_path, capsys):
    assert quality_eval.report(tmp_path / "none.csv") == 2
    assert "--collect" in capsys.readouterr().out


@pytest.mark.parametrize("real", sorted(ROOT.glob("quality_*.csv")), ids=lambda p: p.name)
def test_committed_answer_files_hold_only_demo_data(real):
    with open(real, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows and list(rows[0]) == quality_eval.COLUMNS
    for r in rows:
        assert set(re.findall(r"INC-\d+", r["data"])) <= set(re.findall(r"INC-2026\d{4}", r["data"]))
        assert _unknown_teams(r["data"]) == []  # RAG data says "Team Infrastructure Team"
