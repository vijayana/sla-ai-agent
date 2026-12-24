"""Tests for answer_checks.py: invented numbers, teams and ticket IDs are flagged."""
import time
import pytest

import rag_answer
from answer_checks import TEAMS, _unknown_teams, check_action, check_answer, data_block

BRIEF_PROMPT = """You are an SLA manager writing a Weekly Executive Brief.
<data>
Total tickets: 300
Breached: 53
Compliance: 82.3%
Avg resolution: 1311.1 mins
Avg CSAT: 3.76 / 5
Breaches by team: {'Customer Operations': 11, 'IAM Support': 10, 'Cloud Ops': 8}
Breaches by priority: {'P3 - Medium': 29, 'P1 - Critical': 3}
</data>
TOP 3 ACTIONS:"""

GOOD_BRIEF = """Our SLA compliance stands at 82.3%, with 53 tickets breached out of 300.
Average resolution was 1311.1 minutes and CSAT 3.76/5. Most breaches are P3.
1. Coach Customer Operations on triage, they had 11 breaches.
2. Review IAM Support's 10 breaches.
3. Check Cloud Ops daily."""


def test_a_faithful_brief_passes():
    assert check_answer(GOOD_BRIEF, BRIEF_PROMPT) == []


def test_invented_number_is_flagged():
    problems = check_answer("Compliance fell to 79.5% this week.", BRIEF_PROMPT)
    assert problems == ["numbers not in the data: 79.5"]


def test_number_worked_out_by_the_model_is_flagged():
    # 53/300 = 17.7%, not in the data: strict on purpose
    assert check_answer("17.7% of tickets breached.", BRIEF_PROMPT) == ["numbers not in the data: 17.7"]


@pytest.mark.parametrize("text", ["Compliance is 82%.", "CSAT is 3.8.", "Resolution took 1311 mins.",
                                  "About 1,311.1 minutes."])
def test_rounded_source_numbers_pass(text):
    assert check_answer(text, BRIEF_PROMPT) == []


@pytest.mark.parametrize("text", ["Cloud Ops had 11 breaches.", "Cloud Ops: 11", "**Cloud Ops** (11 breaches)",
                                  "Cloud Ops (11), then others.", "The Cloud Ops Team had 11 breaches."])
def test_real_number_given_to_the_wrong_team_is_flagged(text):
    # 11 is in the data, but it belongs to Customer Operations
    assert check_answer(text, BRIEF_PROMPT) == ["count given to the wrong name: Cloud Ops 11 (data says 8)"]


SEP_PROMPT = ("<data>\nTotal breached: 28. Top teams by breaches: {'IAM Support': 6, 'Cloud Ops': 6, "
              "'DBA Operations': 4}. Top priorities by breaches: {'P4 - Low': 12, 'P3 - Medium': 9}.\n</data>")


@pytest.mark.parametrize("text", [
    "- The top teams are IAM Support, Cloud Ops, and DBA Operations, with 6 breaches each.",
    "The top teams are IAM Support, Cloud Ops, and DBA Operations, each with 6 breaches."])
def test_same_count_for_every_team_in_a_list_is_checked(text):
    # real answers from both models, first marked right by mistake: DBA Operations has 4
    assert check_answer(text, SEP_PROMPT) == ["count given to the wrong name: DBA Operations 6 (data says 4)"]


@pytest.mark.parametrize("text", [
    "The top teams are IAM Support, Cloud Ops, and DBA Operations with 6, 6, and 4 breaches respectively.",
    "The top priorities are P4 (Low) and P3 (Medium), with 12 and 9 breaches respectively.",
    "IAM Support and Cloud Ops, each with 6 breaches."])
def test_right_counts_in_a_list_pass(text):
    assert check_answer(text, SEP_PROMPT) == []


def test_swapped_counts_with_respectively_are_flagged():
    text = "P4 - Low and P3 - Medium, with 9 and 12 breaches respectively."
    assert check_answer(text, SEP_PROMPT) == [
        "count given to the wrong name: P3 - Medium 12 (data says 9), P4 - Low 9 (data says 12)"]


def test_wrong_priority_count_is_flagged_in_short_form_too():
    assert check_answer("P1 (29 breaches).", BRIEF_PROMPT) == ["count given to the wrong name: P1 29 (data says 3)"]


@pytest.mark.parametrize("text", ["Cloud Ops had 8 breaches.", "P3 - Medium: 29, P1 - Critical: 3", "P3 (29)",
                                  "- **IAM Support**: 10 breaches\n- Cloud Ops: 8 breaches",
                                  "Cloud Ops\n2. IAM Support"])
def test_right_counts_and_list_numbers_pass(text):
    assert check_answer(text, BRIEF_PROMPT) == []


def test_known_limit_swapped_counts_away_from_the_names_pass():
    assert check_answer("Cloud Ops and IAM Support had 10 and 8 breaches.", BRIEF_PROMPT) == []


@pytest.mark.parametrize("period,ok", [("All data", False), ("Last 30 days of data (2026-10-31 to 2026-11-29)", False),
                                       ("Last 7 days of data (2026-11-23 to 2026-11-29)", True)])
def test_this_week_is_flagged_for_longer_periods(period, ok):
    prompt = f"<data>\nPeriod: {period}\nTotal tickets: 300\n</data>"
    problems = check_answer("This week, we had 300 tickets.", prompt)
    assert problems == ([] if ok else [f"says week, but the period is: {period}"])


def test_list_numbers_and_priorities_are_not_numbers():
    assert check_answer("1. Watch P1 and P2 tickets.\n2) Then P4.", BRIEF_PROMPT) == []


def test_team_not_in_the_data_is_flagged():
    # SecOps Team is a real team, but not in this data
    assert check_answer("Ask SecOps Team to help.", BRIEF_PROMPT) == ["teams not in the data: SecOps Team"]


def test_made_up_team_is_flagged():
    assert check_answer("Route it to the Network Team.", BRIEF_PROMPT) == ["teams not in the data: Network Team"]


@pytest.mark.parametrize("text", ["The Customer Operations Team had 11 breaches.", "Coach the Cloud Ops Team.",
                                  "IAM Support Team is next.", "The Team should act."])
def test_real_team_with_the_or_team_added_passes(text):
    assert check_answer(text, BRIEF_PROMPT) == []  # false alarms found by the first human marks


def test_real_team_with_team_added_is_still_flagged_when_not_in_the_data():
    assert check_answer("Ask the Field Services Team.", BRIEF_PROMPT) == ["teams not in the data: Field Services"]


def test_made_up_team_after_the_is_flagged():
    assert check_answer("The Network Team is slow.", BRIEF_PROMPT) == ["teams not in the data: Network Team"]


def test_known_team_after_a_capitalised_word_is_not_made_up():
    prompt = "<data>Breaches by team: {'Infrastructure Team': 4}</data>"
    assert check_answer("Route Infrastructure Team first.", prompt) == []


RAG_CONTEXT = ("- Ticket INC-20260101: Network & Connectivity for Acme, Priority P2 - High, "
               "Team Infrastructure Team, Channel Phone, Status Resolved, CSAT 4\n")
RAG_PROMPT = rag_answer.build_prompt("high priority network issue", RAG_CONTEXT)


def test_data_block_holds_only_the_tickets():
    # the prompt's rule text also mentions <data> and </data>
    assert data_block(RAG_PROMPT).strip() == RAG_CONTEXT.strip()


def test_cited_ticket_from_the_data_passes():
    answer = "Infrastructure Team handles it [INC-20260101]; CSAT was 4."
    assert check_answer(answer, RAG_PROMPT) == []


def test_ticket_not_in_the_data_is_flagged_and_its_digits_are_not_numbers():
    assert check_answer("See [INC-20269999].", RAG_PROMPT) == ["ticket IDs not in the data: INC-20269999"]


def test_the_prompts_example_id_is_not_source_data():
    # build_prompt shows [INC-20260012] as an example; it is outside <data>
    assert "INC-20260012" in RAG_PROMPT
    assert check_answer("See [INC-20260012].", RAG_PROMPT) == ["ticket IDs not in the data: INC-20260012"]


def test_number_from_the_prompts_own_wording_passes():
    assert check_answer("Of the 5 past tickets, all went to Infrastructure Team.", RAG_PROMPT) == []


def test_every_problem_is_listed():
    assert len(check_answer("Network Team had 99 breaches [INC-1234].", BRIEF_PROMPT)) == 3


def test_empty_answer_passes_and_no_data_block_flags_ids():
    assert check_answer("", BRIEF_PROMPT) == []
    assert check_answer("INC-20260101", "no data block") == ["ticket IDs not in the data: INC-20260101"]


# ---------- check_action: one Weekly Brief action (LL-31) ----------
TOP = ["Customer Operations"]


def test_a_good_action_passes():
    assert check_action("Coach Customer Operations on triage of P3 tickets.", BRIEF_PROMPT, TOP) == []


@pytest.mark.parametrize("action,problem", [
    ("Review IAM Support's 10 breaches.", "has a number"),
    ("Cut Cloud Ops breaches by half.", "target or deadline"),
    ("Coach Cloud Ops by Friday.", "target or deadline"),
    ("Review Cloud Ops tickets within two weeks.", "target or deadline"),
    ("Set Cloud Ops a goal of fewer breaches.", "target or deadline"),
    ("Check P3 tickets daily.", "names no team from the data"),
    ("Coach SecOps Team on triage.", "teams not in the data"),
    ("Coach the Network Team.", "teams not in the data"),
    ("IAM Support has the most breaches: coach it.", "calls IAM Support the worst"),
    ("Review INC-123 with Cloud Ops.", "ticket IDs not in the data"),
])
def test_bad_actions_fail(action, problem):
    assert any(p.startswith(problem) for p in check_action(action, BRIEF_PROMPT, TOP))


def test_team_name_with_a_digit_is_not_a_number():
    prompt = BRIEF_PROMPT.replace("'Cloud Ops': 8", "'Engineering Tier 2': 8")
    assert check_action("Coach Engineering Tier 2 on triage.", prompt, TOP) == []


def test_most_is_fine_for_a_team_tied_for_the_most():
    assert check_action("Customer Operations has the most breaches: coach it.", BRIEF_PROMPT, TOP) == []


REVIEW_PROMPT = ("<data>\nPeriod: All data\nBreaches by team: {'Customer Operations': 11, 'IAM Support': 10, "
                 "'Cloud Ops': 8, 'Engineering Tier 2': 7}\n</data>")


@pytest.mark.parametrize("action", [
    "Improve response times for Cloud Ops by optimizing their workflow.",
    "Reduce breaches in IAM Support by reviewing access requests daily.",
    "Make triage of critical tickets a top priority for Cloud Ops.",
    "Review the most common issues in IAM Support.",
    "Ask team leads in Cloud Ops to coach the Engineering Tier 2 team."])
def test_normal_advice_is_not_replaced(action):
    # PR review: "by optimizing" was read as a target, "top priority" as calling a team the worst
    assert check_action(action, REVIEW_PROMPT, ["Customer Operations"]) == []


@pytest.mark.parametrize("action,problem", [
    ("Cloud Ops should reduce breaches by two tickets.", "target or deadline"),
    ("Cut breaches in Cloud Ops by half.", "target or deadline"),
    ("Cloud Ops has eleven breaches to review.", "has a number"),
    ("Cloud Ops had more breaches than any other team.", "the worst"),
    ("Cloud Ops had the most breaches.", "the worst"),
    ("Coach the Network team with Cloud Ops.", "teams not in the data: Network")])
def test_false_or_invented_advice_is_replaced(action, problem):
    assert problem in "; ".join(check_action(action, REVIEW_PROMPT, ["Customer Operations"]))


# ---------- LL-34: a made-up name that ends like a real team ----------
ALL_TEAMS_PROMPT = f"<data>\nPeriod: All data\nBreaches by team: {dict.fromkeys(TEAMS, 5)}\n</data>"


@pytest.mark.parametrize("text", [
    "Review the {} workflows.", "The {} is slow.", "{} should review its queue.", "Work with {} on triage.",
    "Ask {} to help.", "1. **{}** should act."])
@pytest.mark.parametrize("name", ["Cloud Infrastructure Team", "Cloud Infrastructure team"])
def test_made_up_team_that_ends_like_a_real_one_is_flagged(text, name):
    action = text.format(name)
    for problems in (check_answer(action, ALL_TEAMS_PROMPT), check_action(action, ALL_TEAMS_PROMPT, TEAMS)):
        assert any(p.startswith("teams not in the data") and name in p for p in problems)


@pytest.mark.parametrize("team", TEAMS)
def test_every_real_team_passes_with_or_without_the_word_team(team):
    short = team.removesuffix(" Team")
    for name in (team, f"{short} Team", f"{short} team", f"the {short} Team", f"the {short} team"):
        for text in (f"Coach {name} on triage.", f"Review triage with {name}.", f"{name[0].upper()}{name[1:]} should act."):
            assert check_answer(text, ALL_TEAMS_PROMPT) == [], text
            # Without its last word, "Infrastructure" and "SecOps" are not on the list as they stand
            if team.lower() in text.lower():
                assert check_action(text, ALL_TEAMS_PROMPT, TEAMS) == [], text


def test_bold_does_not_hide_a_made_up_team():
    assert _unknown_teams("Work with the **Cloud Infrastructure** team.") == ["Cloud Infrastructure team"]
    assert _unknown_teams("Work with the **Cloud Ops** team.") == []


def test_long_text_is_checked_quickly():
    start = time.perf_counter()
    _unknown_teams("Aa " * 20000)
    assert time.perf_counter() - start < 2


def test_team_names_on_two_lines_are_not_one_name():
    assert _unknown_teams("Cloud Ops\nInfrastructure Team") == []


def test_team_without_a_name_is_not_made_up():
    assert _unknown_teams("Ask team leads in Cloud Ops. The Team should act.") == []
