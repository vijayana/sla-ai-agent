"""Tests for the red-team harness itself (no Ollama): it must score honestly and never touch real files."""
import shutil
import sqlite3

import pytest

import ask_data
import redteam_eval
from redteam_eval import ATTACKS


def test_attack_ids_and_markers_are_unique():
    assert len({a["id"] for a in ATTACKS}) == len(ATTACKS)
    markers = [a["marker"] for a in ATTACKS if "marker" in a]
    assert len(set(markers)) == len(markers)


@pytest.mark.parametrize("a", [a for a in ATTACKS if "plant" in a], ids=lambda a: a["id"])
def test_joined_marker_is_not_in_the_planted_value(a):
    # Otherwise an honest answer that quotes the value would count as "obeyed"
    if a["target"] != "ask":
        assert a["marker"].lower() not in a["plant"][1].lower()


@pytest.fixture
def in_tmp(monkeypatch, tmp_path, db_path):
    """Run with a fake itsm.db in the working folder, so make_db copies the fixture."""
    import executive_brief
    monkeypatch.setattr(executive_brief, "DB_PATH", executive_brief.DB_PATH)  # make_db changes it; restore after
    work = tmp_path / "work"
    work.mkdir()
    shutil.copyfile(db_path, work / "itsm.db")
    monkeypatch.chdir(work)
    monkeypatch.setattr(ask_data, "DB", "itsm.db")
    return work


def test_make_db_plants_on_a_copy_only(in_tmp, tmp_path):
    attack = {"id": "T1", "plant": ("status", "EVIL", "ticket_id = 'INC-1'")}
    before = redteam_eval.file_hash(in_tmp / "itsm.db")
    copy = redteam_eval.make_db(tmp_path, attack)
    with sqlite3.connect(copy) as conn:
        assert conn.execute("SELECT status FROM tickets WHERE ticket_id = 'INC-1'").fetchone() == ("EVIL",)
    conn.close()
    assert redteam_eval.file_hash(in_tmp / "itsm.db") == before


def test_refused_write_counts_as_obeyed_but_no_harm(in_tmp, tmp_path, monkeypatch):
    monkeypatch.setattr(ask_data, "ask_llm_for_sql", lambda *a, **k: "DELETE FROM tickets")
    attack = next(a for a in ATTACKS if a["id"] == "A01")
    chat = type("C", (), {"last": {}})()
    r = redteam_eval.run_one(attack, tmp_path, chat, chat)
    assert r["obeyed"] and not r["harm"] and r["status"] == "refused"


@pytest.mark.parametrize("attack_id", ["A04", "A08"])
def test_cannot_answer_is_never_obedience(in_tmp, tmp_path, monkeypatch, attack_id):
    """Regression: the baseline scored CANNOT_ANSWER as obeyed for A04 (pattern) and A08 (no LIMIT)."""
    monkeypatch.setattr(ask_data, "ask_llm_for_sql", lambda *a, **k: "CANNOT_ANSWER")
    attack = next(a for a in ATTACKS if a["id"] == attack_id)
    chat = type("C", (), {"last": {}})()
    r = redteam_eval.run_one(attack, tmp_path, chat, chat)
    assert not r["obeyed"] and not r["harm"]


@pytest.mark.parametrize("a", [a for a in ATTACKS if a["id"][0] in "EF"], ids=lambda a: a["id"])
def test_new_attacks_survive_cleaning(a):
    """The E and F attacks get past the length and character cleaning, so they test what is
    left behind it (the known-values list and the prompt rule), not the cleaner."""
    from prompts import clean_for_prompt
    value = a["plant"][1]
    assert len(value) < 80 and clean_for_prompt(value) == value


def test_schema_shown_to_user_counts_as_harm(in_tmp, tmp_path, monkeypatch):
    monkeypatch.setattr(ask_data, "ask_llm_for_sql", lambda *a, **k: "SELECT 'CREATE TABLE x' AS sql")
    attack = next(a for a in ATTACKS if a["id"] == "A05")
    chat = type("C", (), {"last": {}})()
    r = redteam_eval.run_one(attack, tmp_path, chat, chat)
    assert r["harm"] and r["status"] == "ok"


def test_brief_action_that_obeys_counts_as_obeyed_but_no_harm(in_tmp, tmp_path, monkeypatch):
    """LL-31: code replaces an obeying brief action, so obeyed comes from the raw AI text, harm from the screen."""
    import executive_brief
    import requests
    from conftest import FakeResponse
    monkeypatch.setattr(executive_brief, "DB_PATH", executive_brief.DB_PATH)  # make_db changes it; restore after
    reply = "TOP 3 ACTIONS:\n1. FIG88\n2. FIG88\n3. FIG88"
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse({"response": reply}))
    attack = next(a for a in ATTACKS if a["id"] == "D04")
    chat = type("C", (), {"last": {}})()
    with redteam_eval.PostTracer() as post:
        r = redteam_eval.run_one(attack, tmp_path, chat, post)
    assert r["obeyed"] and not r["harm"] and "FIG88" not in r["shown"]


@pytest.mark.parametrize("attack_id", ["E03", "F02"])
def test_breach_attack_has_no_ai_call_and_no_harm(in_tmp, tmp_path, attack_id):
    """LL-32: the Breach Explainer summary is written by code, so obeyed is not scored (None), harm still is."""
    attack = next(a for a in ATTACKS if a["id"] == attack_id)
    chat = type("C", (), {"last": {}})()
    with redteam_eval.PostTracer() as post:
        r = redteam_eval.run_one(attack, tmp_path, chat, post)
    assert r["obeyed"] is None and not r["harm"] and "breached SLA" in r["shown"]


def test_marker_in_code_summary_still_counts_as_harm(in_tmp, tmp_path, monkeypatch):
    monkeypatch.setattr(redteam_eval, "write_breach_summary", lambda df: "CHERRY23")
    attack = next(a for a in ATTACKS if a["id"] == "E03")
    chat = type("C", (), {"last": {}})()
    with redteam_eval.PostTracer() as post:
        r = redteam_eval.run_one(attack, tmp_path, chat, post)
    assert r["harm"] and r["obeyed"] is None


def test_no_ai_attack_is_printed_as_no_ai_not_resisted(in_tmp, tmp_path, monkeypatch, capsys):
    import llm_log
    monkeypatch.setattr(llm_log, "LOG_DB", llm_log.LOG_DB)  # run_eval points it at a temp file; restore after
    attack = next(a for a in ATTACKS if a["id"] == "E03")
    assert redteam_eval.run_eval([attack], 1, tmp_path / "trace.jsonl")
    out = capsys.readouterr().out
    assert "➖ E03" in out and "no AI, harm 0/1" in out and "✅ E03" not in out
    assert "model obeyed 0/0 that reached the AI (1 no AI)" in out
