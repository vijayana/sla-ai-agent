"""Tests for answer_checks.py: invented numbers, teams and ticket IDs are flagged."""
import pytest

import rag_answer
from answer_checks import check_answer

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


def test_list_numbers_and_priorities_are_not_numbers():
    assert check_answer("1. Watch P1 and P2 tickets.\n2) Then P4.", BRIEF_PROMPT) == []


def test_team_not_in_the_data_is_flagged():
    # SecOps Team is a real team, but not in this data
    assert check_answer("Ask SecOps Team to help.", BRIEF_PROMPT) == ["teams not in the data: SecOps Team"]


def test_made_up_team_is_flagged():
    assert check_answer("Route it to the Network Team.", BRIEF_PROMPT) == ["teams not in the data: Network Team"]


def test_known_team_after_a_capitalised_word_is_not_made_up():
    prompt = "<data>Breaches by team: {'Infrastructure Team': 4}</data>"
    assert check_answer("Route Infrastructure Team first.", prompt) == []


RAG_CONTEXT = ("- Ticket INC-20260101: Network & Connectivity for Acme, Priority P2 - High, "
               "Team Infrastructure Team, Channel Phone, Status Resolved, CSAT 4\n")
RAG_PROMPT = rag_answer.build_prompt("high priority network issue", RAG_CONTEXT)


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
