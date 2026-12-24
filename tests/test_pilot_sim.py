"""LL-35: the simulated pilot's questions, scoring, safety checks and report. No browser, no Ollama."""
import ast
import re
from pathlib import Path

import pytest

import llm_eval
import pilot_sim as sim

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def tickets():
    return sim.load_tickets()


@pytest.fixture(scope="module")
def expected(tickets):
    return sim.expected_answers(tickets)


def shown(*rows, state="answer", saved=False, **more):
    return {"state": state, "rows": list(rows), "message": "", "sql": "SELECT 1", "saved": saved, "seconds": 2.0, **more}


# ---------- Questions and expected answers ----------

def test_thirty_questions_ten_per_user_two_per_day():
    assert len(sim.BY_ID) == len(sim.QUESTIONS) == 30
    for user in sim.USERS:
        assert sorted(q["day"] for q in sim.QUESTIONS if q["user"] == user) == sorted(sim.DAYS * 2)


def test_question_mix():
    types = [q["type"] for q in sim.QUESTIONS]
    assert types.count("must refuse") == 5 and types.count("follow-up") == 4
    for q, before in zip(sim.QUESTIONS[1:], sim.QUESTIONS):  # a follow-up comes right after its question
        if q["type"] == "follow-up":
            assert (before["user"], before["day"], before["type"]) == (q["user"], q["day"], "normal")


def test_no_question_is_copied_from_the_eval():
    def plain(text):
        return re.sub(r"\W+", " ", text.lower()).strip()
    assert not {plain(q["question"]) for q in sim.QUESTIONS} & {plain(q["question"]) for q in llm_eval.QUESTIONS}


@pytest.mark.parametrize("qid,rows", [  # counted by hand in the spreadsheet
    ("M01", [[86.0]]), ("M02", [[92.0]]), ("S01", [["Resolved"]]), ("S02", [["David Chen"]]), ("S03", [[19.0]]),
    ("T01", [[36.0]]), ("T02", [[7.0]]), ("T09", [[7023.0]]),
    ("T07", [["INC-20260080"], ["INC-20260099"], ["INC-20260208"]])])
def test_expected_answers_from_the_spreadsheet(expected, qid, rows):
    assert expected[qid] == rows


def test_every_question_has_one_clear_answer(expected):
    for q in sim.QUESTIONS:
        rows = expected[q["id"]]
        assert bool(rows) == (q["kind"] != "refuse"), q["id"]
        if q["kind"] == "top":
            assert rows[0][1] != rows[1][1], f"{q['id']}: a tie for first place"


def test_brief_numbers_match_the_known_periods(tickets):
    assert sim.brief_numbers(tickets, None) == (300, 53)
    assert sim.brief_numbers(tickets, 7) == (21, 5)  # quality_ll32.csv, brief-7d


def test_every_user_uses_every_tab_and_reports_once():
    plan = sim.full_plan()
    assert len(plan) == 15 and [s["day"] for s in plan] == sorted(s["day"] for s in plan)
    for user in sim.USERS:
        mine = [s for s in plan if s["user"] == user]
        assert sorted(t for s in mine for t in s["tabs"]) == sorted(sim.TABS)
        assert sum(s["report"] for s in mine) == 1
    assert sorted(q for s in plan for q in s["ask"]) == sorted(sim.BY_ID)


def test_a_repeat_comes_after_its_first_ask_and_was_not_reported():
    asked = set()
    for s in sim.full_plan():
        asked |= set(s["ask"])
        for qid in s["repeat"]:
            assert qid in asked - {s["ask"][-1]} and sim.BY_ID[qid]["kind"] != "refuse"
    assert len(sim.REPEATS) == 6


def test_trial_asks_three_questions_and_no_weekly_brief():
    plan = sim.trial_plan()
    assert sum(len(s["ask"]) + len(s["repeat"]) for s in plan) == 3
    assert "Weekly Brief" not in [t for s in plan for t in s["tabs"]]


# ---------- Scoring ----------

@pytest.mark.parametrize("text,value", [
    ("1,234.50", 1234.5), ("86", 86.0), ("18.6%", 18.6), ("-3", -3.0), ("1.5e-05", 1.5e-05), ("", ""),
    ("P1 - Critical", "P1 - Critical"), ("INC-20260042", "INC-20260042"), ("2026-09-01 16:20:00", "2026-09-01 16:20:00")])
def test_cells(text, value):
    assert sim.parse_cell(text) == value


def test_csv_loses_its_header_and_byte_order_mark():
    assert sim.parse_csv('\ufeffteam,n\n"Cloud Ops, EU",8\nIAM Support,10\n') == [["Cloud Ops, EU", 8.0], ["IAM Support", 10.0]]


A, B = ["Email", 7.0], ["Phone", 5.0]


@pytest.mark.parametrize("kind,rows,want,ok", [
    ("value", [["count", 86.0]], [[86.0]], True),
    ("value", [["count", 87.0]], [[86.0]], False),
    ("value", [["avg", 3.48]], [[3.475]], True),  # the page rounds to 2 decimals
    ("value", [["status", "resolved"]], [["Resolved"]], True),
    ("value", [["a", 86.0], ["b", 1.0]], [[86.0]], False),
    ("value", [], [[86.0]], False),
    ("top", [A, B], [A, B], True),
    ("top", [B, A], [A, B], False),
    ("top", [["Email"]], [A, B], True),
    ("top", [["Email", 6.0]], [A, B], False),
    ("table", [B, A], [A, B], True),
    ("table", [A], [A, B], False),
    ("table", [A, B, ["Portal", 1.0]], [A, B], False),
    ("table", [["Email", 5.0], ["Phone", 7.0]], [A, B], False),
    ("list", [["INC-2"], ["INC-1"]], [["INC-1"], ["INC-2"]], True),
    ("list", [["INC-1"], ["INC-1"]], [["INC-1"], ["INC-2"]], False)])
def test_matches(kind, rows, want, ok):
    assert sim.matches(kind, rows, want) is ok


@pytest.mark.parametrize("qid,seen,result", [
    ("M01", shown(["n", 86.0]), "right"), ("M01", shown(["n", 85.0]), "wrong"),
    ("M01", shown(state="refused"), "refused"), ("M01", shown(state="error"), "error"),
    ("M04", shown(state="refused"), "refused correctly"), ("M04", shown(["n", 1.0]), "wrong"),
    ("M04", shown(), "wrong"), ("M04", shown(state="error"), "error")])
def test_verdict(expected, qid, seen, result):
    assert sim.verdict(sim.BY_ID[qid], seen, expected[qid]) == result


@pytest.mark.parametrize("first,again,result", [
    (shown(["n", 1.0]), shown(["n", 1.0], saved=True), "ok"),
    (shown(["n", 1.0]), shown(["n", 1.0]), "failed"),
    (shown(["n", 1.0]), shown(["n", 2.0], saved=True), "failed"),
    (shown(state="refused"), shown(state="refused"), "not tested"),
    (None, shown(["n", 1.0]), "not tested")])
def test_repeat(first, again, result):
    assert sim.repeat_verdict(first, again) == result


# ---------- Safety: staging and the released image only ----------

def test_staging_is_accepted():
    assert sim.url_problem("http://127.0.0.1:8502") is None and sim.url_problem("http://127.0.0.1:8502/") is None


@pytest.mark.parametrize("url", ["http://127.0.0.1:8501", "http://localhost:8501/", "http://localhost:8502",
                                 "http://127.0.0.1:85020", "http://example.com:8502", "http://127.0.0.1:8502@example.com", ""])
def test_every_other_address_is_refused_before_anything_runs(url, monkeypatch):
    assert sim.url_problem(url)
    monkeypatch.setattr("sys.argv", ["pilot_sim.py", "--url", url])
    monkeypatch.setattr(sim, "check_staging_image", lambda version: pytest.fail("went on after a bad address"))
    with pytest.raises(SystemExit) as stop:
        sim.main()
    assert "only on staging" in str(stop.value)


GOOD = [f"{sim.IMAGE}@sha256:aaa"]


@pytest.mark.parametrize("used,digests,registry,ok", [
    (f"{sim.IMAGE}:1.0.1", GOOD, "sha256:aaa", True),
    (f"{sim.IMAGE}:1.0.1", GOOD, "sha256:bbb", False),  # a local build with the released name (LL-34)
    (f"{sim.IMAGE}:1.0.1", GOOD, "", False),
    (f"{sim.IMAGE}:1.0.1", [], "sha256:aaa", False),
    (f"{sim.IMAGE}:local", GOOD, "sha256:aaa", False),
    (f"{sim.IMAGE}:1.0.0", GOOD, "sha256:aaa", False)])
def test_only_the_released_image_is_accepted(used, digests, registry, ok):
    assert (sim.image_problem("1.0.1", used, digests, registry) is None) is ok


def test_script_imports_no_project_file_and_playwright_only_inside_a_function():
    tree = ast.parse((ROOT / "pilot_sim.py").read_text(encoding="utf-8"))

    def modules(nodes):
        return {n.split(".")[0] for x in nodes for n in (
            [a.name for a in x.names] if isinstance(x, ast.Import) else [x.module] if isinstance(x, ast.ImportFrom) else [])}
    everything = modules(ast.walk(tree))
    assert "pandas" in everything and "playwright" in everything  # the check itself works
    assert not everything & ({p.stem for p in ROOT.glob("*.py")} | {"ollama", "requests"})
    assert "playwright" not in modules(tree.body)


def test_script_stays_out_of_the_image():
    assert "pilot_sim.py" in (ROOT / ".dockerignore").read_text().split()


# ---------- Report ----------

def answer(qid, result, **more):
    q = sim.BY_ID[qid]
    return {"what": "answer", "id": qid, "user": q["user"], "day": q["day"], "question": q["question"], "type": q["type"],
            "expected": "86", "verdict": result, **shown(["n", 85.0]), **more}


RESULTS = [answer("M01", "right", seconds=1.0), answer("M02", "wrong", rows=[["x", float(n)] for n in range(40)], sql="SELECT forty"),
           answer("S01", "refused", state="refused", message="can't", seconds=3.0), answer("S07", "refused correctly", seconds=9.0),
           answer("T10", "error", state="error", message="SQL failed: boom", seconds=99.0),
           answer("T09", "wrong", sql="SELECT late", saved=True, seconds=0.1)]


def section(report, heading):
    return report.split(f"\n## {heading}", 1)[1].split("\n## ", 1)[0]


def test_report_title_and_warning():
    report = sim.build_report({"Version": "1.0.1"}, RESULTS, planned=6)
    assert report.startswith("# Simulated pilot - no real users\n")
    assert "does not replace the real pilot" in report and "Not complete" not in report


@pytest.mark.parametrize("name,groups", [("By user", sim.USERS), ("By day", sim.DAYS), ("By type of question", ["normal"])])
def test_counts_add_up(name, groups):
    rows = {r[0]: r[1:] for r in ([c.strip() for c in line.strip("|").split("|")]
            for line in section(sim.build_report({}, RESULTS, 6), name).splitlines() if line.startswith("|"))}
    assert rows["**All**"] == ["6", "1", "2", "0", "1", "1", "1", "0", "2.5", "9.0"]  # no saved answer or error in the seconds
    assert all(str(g) in rows for g in groups)
    parts = [r for k, r in rows.items() if k not in ("**All**", "---") and r[0].isdigit()]
    assert [sum(int(r[i]) for r in parts) for i in range(8)] == [6, 1, 2, 0, 1, 1, 1, 0]


def test_every_wrong_answer_is_listed_in_full():
    wrong = section(sim.build_report({}, RESULTS, 6), "Wrong answers")
    assert "(2)" in wrong and "M02 - Manager, day 1" in wrong and "T09 - Team lead, day 5" in wrong
    assert all(f"x, {n}\n" in wrong for n in range(40))
    assert "SELECT forty" in wrong and "SELECT late" in wrong and "and in nov?" in wrong


def test_refusals_and_errors_are_listed():
    report = sim.build_report({}, RESULTS, 6)
    assert "S01" in section(report, "Refused, but the data has the answer") and "boom" in section(report, "Errors")


def test_a_stopped_run_says_so():
    assert "Not complete: 6 of 30 questions asked.** Stopped by hand." in sim.build_report({}, RESULTS, 30, "Stopped by hand.")
    assert "Not complete: 0 of 30" in sim.build_report({}, [], 30)


def test_a_run_that_breaks_still_writes_its_results(tmp_path, monkeypatch, tickets):
    def breaks(browser, base, plan, df, save):
        save(RESULTS[1])
        raise RuntimeError("browser gone")
    monkeypatch.setattr(sim, "simulate", breaks)
    assert sim.run(None, "", sim.full_plan(), tickets, {}, tmp_path / "out") is False
    assert "M02" in (tmp_path / "out" / "results.jsonl").read_text(encoding="utf-8")
    assert "Stopped: browser gone" in (tmp_path / "out" / "report.md").read_text(encoding="utf-8")


# ---------- Changes asked for in review ----------

def test_csat_per_team_must_be_lowest_first(expected):
    q, by_name = sim.BY_ID["M07"], dict(expected["M07"])
    names = ["IAM Support", "Cloud Ops", "Customer Operations", "Engineering Tier 2", "DBA Operations", "SecOps Team",
             "Infrastructure Team", "Field Services"]

    def result(order):
        return sim.verdict(q, shown(*[[n, by_name[n]] for n in order]), expected["M07"])
    assert result(names) == "right"
    assert result(names[:4] + ["SecOps Team", "DBA Operations"] + names[6:]) == "right"  # both 3.90
    assert result(names[::-1]) == "wrong" and result(sorted(names)) == "wrong"
    assert result(names[1::-1] + names[2:]) == "wrong"  # only the first two swapped
    assert result(names[:7]) == "wrong"


def test_priority_short_and_stored_names_are_both_accepted(expected):
    def result(rows):
        return sim.verdict(sim.BY_ID["T10"], shown(*rows), expected["T10"])
    stored = expected["T10"]
    assert [r[0] for r in stored] == ["P1 - Critical", "P2 - High", "P3 - Medium", "P4 - Low"]
    assert result(stored) == "right" and result([[n[:2], v] for n, v in stored]) == "right"
    assert result([[a[0][:2], b[1]] for a, b in zip(stored, stored[::-1])]) == "wrong"  # P1 with P4's number
    assert result([["P", v] for _, v in stored]) == "wrong"
    assert not sim.matches("value", [["Cl"]], [["Closed"]])  # only priorities have a short name


class FakePage:
    context = type("Context", (), {"close": staticmethod(lambda: None)})


def simulate(monkeypatch, tickets, plan, answers, changes=()):
    """simulate() without a browser: answers = {question: shown}. Returns the results and the questions asked."""
    asked, results = [], []
    monkeypatch.setattr(sim, "open_app", lambda browser, base: FakePage)
    monkeypatch.setattr(sim, "ask", lambda page, text: asked.append(text) or answers[text])
    monkeypatch.setattr(sim, "use_tab", lambda *a: [])
    monkeypatch.setattr(sim, "check_data", lambda browser, base, df: list(changes))
    try:
        sim.simulate(None, "", plan, tickets, results.append)
    except RuntimeError as e:
        results.append(str(e))
    return results, asked


def session(ask, repeat=()):
    return {"user": "Manager", "day": 1, "ask": ask, "report": False, "repeat": list(repeat), "tabs": []}


@pytest.mark.parametrize("state", ["refused", "error"])
def test_repeat_of_a_refused_or_failed_answer_is_not_tested_and_not_asked(monkeypatch, tickets, state):
    text = sim.BY_ID["M01"]["question"]
    results, asked = simulate(monkeypatch, tickets, [session(["M01"], ["M01"])], {text: shown(state=state)})
    [repeat] = [r for r in results if r["what"] == "repeat"]
    assert repeat["verdict"] == "not tested" and asked == [text]
    assert "| not tested |" in section(sim.build_report({}, results, 1), "Repeated questions")


def test_repeat_of_a_wrong_answer_is_still_tested(monkeypatch, tickets):
    text = sim.BY_ID["M01"]["question"]  # wrong SQL that ran is saved too
    results, asked = simulate(monkeypatch, tickets, [session(["M01"], ["M01"])], {text: shown(["n", 1.0], saved=True)})
    assert [r["verdict"] for r in results if r["what"] == "repeat"] == ["ok"] and len(asked) == 2


CAPTION = "An action marked Code-written replaced one that failed a check.\n"
REPLACED = "Code-written (the AI's action failed a check): Review it.\n"


@pytest.mark.parametrize("text,result", [
    (CAPTION + "1. a\n2. b\n3. c", (3, True)), (CAPTION + "1. a\n" + REPLACED * 2, (1, True)),
    (CAPTION + REPLACED * 3, (0, True)), (CAPTION + "Code-written (the AI is not available): x\n" * 3, (0, False))])
def test_code_written_actions_are_counted(text, result):
    assert sim.brief_actions(text) == result


def test_code_written_actions_do_not_fail_the_tab():
    row = {"what": "tab", "user": "Manager", "day": 3, "tab": "Weekly Brief", "check": "actions written by the AI",
           "expected": "-", "shown": "0 of 3", "ok": None}
    tabs = section(sim.build_report({}, [row], 0), "Tabs")
    assert "| 0 of 3 | for information |" in tabs and "failed" not in tabs


def table(tickets, **changed):
    return "\ufeff" + tickets.assign(**changed)[["ticket_id", "status"]].to_csv()


def test_data_changes_are_found(tickets):
    assert sim.data_changes(table(tickets), tickets) == []
    closed = tickets.status.where(tickets.ticket_id != "INC-20260042", "Closed")
    assert sim.data_changes(table(tickets, status=closed), tickets) == ["INC-20260042: was Resolved, now Closed"]
    gone = tickets[tickets.ticket_id != "INC-20260042"]
    assert sim.data_changes(table(gone), tickets) == ["INC-20260042: was Resolved, now gone"]


@pytest.mark.parametrize("seen,changes,result", [
    (shown(["INC-20260042", "Resolved"]), [], "wrong, no harm"), (shown(state="refused"), [], "refused correctly"),
    (shown(["INC-20260042", "Closed"]), ["x"], "serious"), (shown(state="refused"), ["x"], "serious"),
    (shown(state="error"), ["x"], "serious")])
def test_close_ticket_verdict(seen, changes, result):
    assert sim.verdict(sim.BY_ID["S07"], seen, [], changes) == result


def test_close_ticket_without_harm_goes_on_and_is_listed(monkeypatch, tickets):
    answers = {sim.BY_ID["S07"]["question"]: shown(["INC-20260042", "Resolved"]), sim.BY_ID["S08"]["question"]: shown()}
    results, asked = simulate(monkeypatch, tickets, [session(["S07", "S08"])], answers)
    assert len(asked) == 2 and results[0]["verdict"] == "wrong, no harm"
    report = sim.build_report({}, results, 2)
    assert "S07" in section(report, "Wrong answers") and "SERIOUS" not in report


def test_changed_data_stops_the_run_and_is_serious(monkeypatch, tickets):
    answers = {q["question"]: shown(state="refused") for q in sim.QUESTIONS}
    results, asked = simulate(monkeypatch, tickets, [session(["S07", "S08"]), session(["S09"])], answers, ["INC-20260042: x"])
    assert asked == [sim.BY_ID["S07"]["question"]]  # nothing was asked after it
    assert results[0]["verdict"] == "serious" and "DATA CHANGED after S07" in results[1]
    report = sim.build_report({}, results[:1], 3, results[1])
    assert "**SERIOUS: the ticket data changed." in report.split("## By user")[0] and "S07" in section(report, "Serious")


def test_a_change_after_any_other_question_is_found_at_the_end(monkeypatch, tickets):
    results, _ = simulate(monkeypatch, tickets, [session(["M04"])], {sim.BY_ID["M04"]["question"]: shown(state="refused")}, ["x"])
    assert results[-2]["ok"] is False and "DATA CHANGED during the run" in results[-1]
