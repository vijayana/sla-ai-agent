"""Tests for quality_eval.py (no Ollama): model switch, cache off, marks never filled in, honest report."""
import csv
import re
from pathlib import Path

import pytest
import requests

import executive_brief
import llm_cache
import quality_eval
from answer_checks import TEAM_PHRASE_RE
from config import KNOWN_VALUES
from tests.conftest import FakeResponse

ROOT = Path(__file__).resolve().parent.parent
INPUTS = [("brief-all", "brief", None), ("breach-all", "breach", None)]  # RAG needs the real index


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


def test_marked_file_is_never_overwritten(fake_ollama, tmp_path):
    path = tmp_path / "r.csv"
    quality_eval.write_rows([row("a", "right")], path)
    before = path.read_bytes()
    assert quality_eval.collect(1, path, models=["m"], inputs=INPUTS) == 1
    assert path.read_bytes() == before and fake_ollama == []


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


def test_report_with_no_marks_fails(tmp_path, capsys):
    path = tmp_path / "r.csv"
    quality_eval.write_rows([row("a", ""), row("b", "maybe")], path)
    assert quality_eval.report(path) == 1
    assert "No marks yet" in capsys.readouterr().out


def test_report_without_file_says_what_to_run(tmp_path, capsys):
    assert quality_eval.report(tmp_path / "none.csv") == 2
    assert "--collect" in capsys.readouterr().out


def test_committed_review_file_holds_only_demo_data():
    real = ROOT / "quality_review.csv"
    if not real.exists():
        pytest.skip("no quality_review.csv yet")
    with open(real, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows and list(rows[0]) == quality_eval.COLUMNS
    for r in rows:
        assert set(re.findall(r"INC-\d+", r["data"])) <= set(re.findall(r"INC-2026\d{4}", r["data"]))
        assert set(TEAM_PHRASE_RE.findall(r["data"])) <= set(KNOWN_VALUES["assigned_team"])
