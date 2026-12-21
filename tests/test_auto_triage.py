import pytest

from auto_triage import (
    CATEGORY_TO_TEAM, REAL_TEAMS, SUGGESTIONS, _whole_word, find_similar, get_suggestion, predict_triage,
)


def test_whole_word_does_not_match_inside_words():
    assert _whole_word("db is down", "db")
    assert not _whole_word("dbx tool", "db")
    assert _whole_word("Cannot Login today", "cannot login")


@pytest.mark.parametrize("title,desc,team,prio", [
    ("Payment failed", "Customer payment deducted but invoice still unpaid", "Customer Operations", "P1 - Critical"),
    ("VPN", "vpn connectivity drops", "Infrastructure Team", "P4 - Low"),
    ("Cannot login", "user cannot login after reset", "IAM Support", "P1 - Critical"),
    ("Phishing", "user clicked a phishing email", "SecOps Team", "P2 - High"),
    ("Laptop", "laptop keyboard broken", "Field Services", "P4 - Low"),
    ("Slow", "slow query on database", "DBA Operations", "P3 - Medium"),
    ("Hello", "nothing special here", "Customer Operations", "P4 - Low"),
])
def test_predict_triage_without_category(title, desc, team, prio):
    got_team, got_prio, reason = predict_triage(title, desc)
    assert (got_team, got_prio) == (team, prio)
    assert reason


@pytest.mark.parametrize("category,team", CATEGORY_TO_TEAM.items())
def test_category_decides_team(category, team):
    # Even a login keyword can't override an explicit category
    assert predict_triage("cannot login", "password reset", category)[0] == team


def test_priority_ignores_category_text():
    # "Billing & Account" contains "billing" (a P3 keyword) - must not raise priority
    _, prio, _ = predict_triage("Question", "general question", "Billing & Account")
    assert prio == "P4 - Low"


def test_predicted_team_is_always_real():
    for title in ["", "random", "server outage", "docker deploy"]:
        assert predict_triage(title, "")[0] in REAL_TEAMS


def test_find_similar_prefers_met_tickets_fastest_first(patch_db):
    df = find_similar("Billing & Account", "Customer Operations")
    assert df["ticket_id"].tolist() == ["INC-8", "INC-3"]  # INC-4 breached, excluded


def test_find_similar_falls_back_to_team(patch_db):
    df = find_similar("Unknown", "Field Services")
    assert df["ticket_id"].tolist() == ["INC-5"]


def test_find_similar_handles_missing_db(monkeypatch, tmp_path):
    import auto_triage
    monkeypatch.setattr(auto_triage, "DB", str(tmp_path / "missing" / "nope.db"))
    assert find_similar("x", "y").empty


@pytest.mark.parametrize("category", SUGGESTIONS)
def test_every_category_has_a_suggestion(category):
    assert get_suggestion(category, "") == SUGGESTIONS[category]


def test_suggestion_partial_match():
    assert get_suggestion("billing & account (EU)", "") == SUGGESTIONS["Billing & Account"]
