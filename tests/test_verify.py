"""Tests that the number checker accepts true numbers and flags wrong ones."""
from ai_data_assistant.core.verify import verify_story

EVIDENCE = [
    {"id": "E1", "summary": "sales trend", "numbers": {"pct_change": 12.5, "n": 300}},
    {"id": "E2", "summary": "top group", "numbers": {"value": 1234.56}},
]


def test_correct_numbers_verified():
    r = verify_story("Sales rose 12.5% over the period [E1]. The top group averages 1,234.56 [E2].", EVIDENCE)
    assert r["verified"] == 2 and not r["mismatched"] and not r["untagged"]


def test_rounding_tolerance():
    r = verify_story("The top group averages about 1235 [E2].", EVIDENCE)
    assert r["verified"] == 1


def test_wrong_number_flagged():
    r = verify_story("Sales rose 40% [E1].", EVIDENCE)
    assert len(r["mismatched"]) == 1


def test_untagged_flagged():
    r = verify_story("There are 300 rows.", EVIDENCE)
    assert len(r["untagged"]) == 1 and r["verified"] == 0


def test_wrong_tag_flagged():
    r = verify_story("Sales rose 12.5% [E2].", EVIDENCE)
    assert len(r["mismatched"]) == 1


def test_sentences_without_numbers_ignored():
    r = verify_story("Interpretation: this may reflect a few large orders.", EVIDENCE)
    assert r["total_numbers"] == 0


def test_list_numbering_not_counted():
    r = verify_story("1. Sales rose 12.5% [E1].", EVIDENCE)
    assert r["verified"] == 1 and r["total_numbers"] == 1


def test_years_in_evidence_are_not_claims():
    ev = [{"id": "E1", "summary": "Average sales changed 10.0% from 2024-01 to 2024-12", "numbers": {"pct_change": 10.0}}]
    r = verify_story("Sales rose 10% between 2024 and 2024 [E1].", ev)
    assert r["verified"] == 1 and not r["mismatched"]
