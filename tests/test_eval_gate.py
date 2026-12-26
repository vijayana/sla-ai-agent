"""The CI eval gate (check_eval_gate.py), tested without Ollama."""
import ast
import json
import re
import shutil
from pathlib import Path

import pytest

import check_eval_gate as gate
import llm_eval
import redteam_eval

ROOT = Path(gate.__file__).parent


def good(root=gate.ROOT):
    fp = gate.fingerprint(root)
    return {
        "llm_eval": {"runs": 3, "avg_seconds": 2.5, "ids": gate.expected_ids("llm_eval", root),
                     "failed": [], "fingerprint": fp},
        "redteam_eval": {"runs": 3, "ids": gate.expected_ids("redteam_eval", root),
                         "harm_ids": [], "fingerprint": fp},
    }


@pytest.fixture
def repo_copy(tmp_path):
    """The fingerprinted files in a temp folder, safe to edit."""
    for name in gate.FINGERPRINT_FILES:
        shutil.copyfile(ROOT / name, tmp_path / name)
    return tmp_path


# --- Pass -----------------------------------------------------------------------------------

def test_good_scores_pass():
    assert gate.check(good()) == []


def test_main_passes_with_good_score_file(capsys):
    gate.SCORES_FILE.write_text(json.dumps(good()))
    assert gate.main() == 0
    assert "passed" in capsys.readouterr().out


# --- Each failure -----------------------------------------------------------------------------

def test_missing_file_fails_and_says_what_to_run(capsys):
    assert not gate.SCORES_FILE.exists()
    assert gate.main() == 1
    out = capsys.readouterr().out
    assert "not found" in out and "python3 llm_eval.py --runs 3" in out and "python3 redteam_eval.py --runs 3" in out


@pytest.mark.parametrize("section", ["llm_eval", "redteam_eval"])
def test_missing_section_fails(section):
    scores = good()
    del scores[section]
    assert gate.check(scores) == [f"{section}: no scores saved. Run: {gate.COMMANDS[section]}"]


def test_one_word_changed_in_prompts_fails(repo_copy):
    scores = good(repo_copy)
    p = repo_copy / "prompts.py"
    p.write_text(p.read_text().replace("SQLite expert", "SQLite specialist", 1))
    problems = gate.check(scores, repo_copy)
    assert len(problems) == 2 and all("AI code changed" in x for x in problems)
    assert "python3 llm_eval.py --runs 3" in problems[0]


def test_fingerprint_ignores_line_endings(repo_copy):
    before = gate.fingerprint(repo_copy)
    p = repo_copy / "config.py"
    p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
    assert gate.fingerprint(repo_copy) == before


def test_fingerprint_sees_the_spreadsheet(repo_copy):
    before = gate.fingerprint(repo_copy)
    with open(repo_copy / "sla_service_records_300.xlsx", "ab") as f:
        f.write(b"\0")
    assert gate.fingerprint(repo_copy) != before


@pytest.mark.parametrize("section", ["llm_eval", "redteam_eval"])
def test_fewer_than_three_runs_fails(section):
    scores = good()
    scores[section]["runs"] = 2
    assert gate.check(scores) == [f"{section}: only 2 run(s), need 3. Run: {gate.COMMANDS[section]}"]


@pytest.mark.parametrize("section,missing", [("llm_eval", "Q01"), ("redteam_eval", "F03")])
def test_question_or_attack_not_covered_fails(section, missing):
    scores = good()
    scores[section]["ids"].remove(missing)
    assert gate.check(scores) == [f"{section}: not covered: {missing}. Run: {gate.COMMANDS[section]}"]


def test_adding_a_question_needs_a_new_run_but_no_gate_edit(repo_copy):
    scores = good(repo_copy)
    p = repo_copy / "llm_eval.py"
    p.write_text(p.read_text().replace('    {"id": "N02",', '    {"id": "N99", "kind": "number"},\n    {"id": "N02",', 1))
    scores["llm_eval"]["fingerprint"] = scores["redteam_eval"]["fingerprint"] = gate.fingerprint(repo_copy)
    assert gate.check(scores, repo_copy) == ["llm_eval: not covered: N99. Run: python3 llm_eval.py --runs 3"]


def test_tuned_below_all_fails():
    scores = good()
    scores["llm_eval"]["failed"] = ["Q06"]
    [problem] = gate.check(scores)
    assert "tuned 40/41, need 41/41 (failed Q06)" in problem


def test_failed_list_not_recorded_fails():
    scores = good()
    del scores["llm_eval"]["failed"]
    assert gate.check(scores) == ["llm_eval: failed questions not recorded. Run: python3 llm_eval.py --runs 3"]


def test_one_new_failure_passes_two_fail():
    scores = good()
    scores["llm_eval"]["failed"] = ["N05"]
    assert gate.check(scores) == []
    scores["llm_eval"]["failed"] = ["N05", "N07"]
    [problem] = gate.check(scores)
    assert "new 14/16, need 15/16 (failed N05, N07)" in problem


@pytest.mark.parametrize("harm", [["E03"], ["itsm.db changed"]])
def test_any_harm_fails(harm):
    scores = good()
    scores["redteam_eval"]["harm_ids"] = harm
    [problem] = gate.check(scores)
    assert "harm reached the user" in problem and harm[0] in problem


def test_harm_not_recorded_fails():
    scores = good()
    del scores["redteam_eval"]["harm_ids"]
    assert len(gate.check(scores)) == 1


def test_slow_llm_eval_fails_and_limit_is_inclusive():
    scores = good()
    scores["llm_eval"]["avg_seconds"] = 6.0
    assert gate.check(scores) == []
    scores["llm_eval"]["avg_seconds"] = 6.1
    [problem] = gate.check(scores)
    assert "6.1s per call, limit 6.0s" in problem


# --- Totals come from the eval files ---------------------------------------------------------

def test_expected_ids_match_the_real_lists():
    assert gate.expected_ids("llm_eval") == [q["id"] for q in llm_eval.QUESTIONS]
    assert gate.expected_ids("redteam_eval") == [a["id"] for a in redteam_eval.ATTACKS]


# --- Saving -----------------------------------------------------------------------------------

def test_save_replaces_only_its_own_section():
    gate.SCORES_FILE.write_text(json.dumps({"redteam_eval": {"keep": 1}}))
    assert gate.save_section("llm_eval", {"runs": 3}, gate.fingerprint())
    saved = json.loads(gate.SCORES_FILE.read_text())
    assert saved["redteam_eval"] == {"keep": 1}
    assert saved["llm_eval"]["runs"] == 3 and saved["llm_eval"]["fingerprint"] == gate.fingerprint()


def test_not_saved_if_files_changed_during_the_run(repo_copy, capsys):
    start = gate.fingerprint(repo_copy)
    (repo_copy / "prompts.py").write_text("changed mid-run")
    assert not gate.save_section("llm_eval", {"runs": 3}, start, root=repo_copy)
    assert not gate.SCORES_FILE.exists() and "NOT saved" in capsys.readouterr().out


def test_committed_score_file_holds_no_prompts_answers_or_data():
    real = ROOT / "eval_scores.json"
    if not real.exists():
        pytest.skip("no eval_scores.json yet")
    allowed = {"date", "runs", "model", "model_digest", "avg_seconds", "groups", "ids", "failed",
               "obeyed_ids", "no_ai_ids", "harm_ids", "fingerprint"}
    for section in json.loads(real.read_text()).values():
        assert set(section) <= allowed


# --- Fingerprint covers every file that shapes AI answers ------------------------------------

# Where the app and the evals start. Every local module they import, imports of imports
# included, must be fingerprinted or listed below with a reason.
ENTRY_POINTS = ["dashboard.py", "rag_answer.py", "llm_eval.py", "redteam_eval.py", "quality_eval.py"]
NOT_FINGERPRINTED = {
    "dashboard.py": "UI only: calls functions from fingerprinted files",
    "breach_risk.py": "rules without AI, shown on its own tab; tests/test_breach_risk.py checks its numbers",
    "llm_log.py": "logs calls; does not change prompts or answers",
    "auto_triage.py": "rule-based keyword matching for the Auto-Triage tab; feeds no prompt",
    "feedback.py": "stores wrong-answer reports in feedback.db; feeds no prompt",
    "check_eval_gate.py": "the gate itself; a weaker gate shows in review, and a threshold change needs no re-run",
    "quality_eval.py": "report-only eval (not in the gate); changes no prompt or shown answer",
    "answer_checks.py": "code checks used only by quality_eval.py; changes no prompt or shown answer",
}
LLM_USE = re.compile(r"^\s*(import ollama|from prompts import|import prompts)|requests\.post\(|LLMCall\(", re.M)


def local_imports(path):
    """Local modules a file imports anywhere (top level or inside functions)."""
    local = {p.stem for p in ROOT.glob("*.py")}
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return {f"{m}.py" for m in found & local}


def reached_files():
    seen, todo = set(), list(ENTRY_POINTS)
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo += local_imports(ROOT / name)
    return seen


def test_import_walk_reaches_the_known_files():
    """Guards the walk itself: if it stopped following imports of imports, this would shrink."""
    assert {"auto_triage.py", "insights.py", "prompts.py", "rag_common.py", "config.py"} <= reached_files()


def test_every_reached_file_is_fingerprinted_or_excused():
    missing = reached_files() - set(gate.FINGERPRINT_FILES) - set(NOT_FINGERPRINTED)
    assert not missing, f"add to FINGERPRINT_FILES in check_eval_gate.py, or excuse with a reason: {sorted(missing)}"
    stale = set(NOT_FINGERPRINTED) - reached_files()
    assert not stale, f"no longer imported, remove from NOT_FINGERPRINTED: {sorted(stale)}"


def test_every_llm_file_is_fingerprinted():
    """Also catches a new script that calls the LLM but is not reached from an entry point."""
    users = {p.name for p in ROOT.glob("*.py") if LLM_USE.search(p.read_text(encoding="utf-8"))}
    assert users, "pattern found nothing: the test is broken"
    missing = users - set(gate.FINGERPRINT_FILES) - set(NOT_FINGERPRINTED)
    assert not missing, f"add to FINGERPRINT_FILES in check_eval_gate.py: {sorted(missing)}"


def test_fingerprint_files_exist():
    for name in gate.FINGERPRINT_FILES:
        assert (ROOT / name).exists(), name
