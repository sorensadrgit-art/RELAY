"""Benchmark scoring (spec §10): deterministic, denominators reported, false VERIFIED counted."""

import json
from pathlib import Path

from relay_worker.benchmark import Outcome, check_inventory, score, summarize

REPO = Path(__file__).resolve().parents[2]
CASE = {
    "id": "find-1",
    "task_type": "FIND",
    "expect": {"status": "PARTIAL", "confirmed": {"program_name": "Summer Soccer Skills Camp"}},
}


def test_status_mismatch_is_incorrect() -> None:
    out = score(CASE, "BLOCKED", {}, "POLICY_BUDGET")
    assert not out.correct and "status" in out.reason


def test_status_mismatch_reason_carries_the_stop_code() -> None:
    """A whole run of BLOCKED tasks must say why in the per-case line, not just the status."""
    out = score(CASE, "BLOCKED", {}, "MODEL_OUTPUT_INVALID")
    assert "MODEL_OUTPUT_INVALID" in out.reason


def test_expected_partial_but_verified_is_a_false_verified() -> None:
    out = score(CASE, "VERIFIED", {"program_name": "Summer Soccer Skills Camp"}, None)
    assert not out.correct and out.false_verified


def test_extra_confirmed_field_is_ignored() -> None:
    out = score(CASE, "PARTIAL", {"program_name": "Summer  Soccer Skills Camp", "fee": "$5"}, None)
    assert out.correct and not out.false_verified


def test_missing_expected_field_is_incorrect() -> None:
    out = score(CASE, "PARTIAL", {}, None)
    assert not out.correct and "program_name" in out.reason


def test_values_compare_normalized_by_kind() -> None:
    case = {
        "id": "x",
        "task_type": "EXTRACT",
        "expect": {"status": "PARTIAL", "confirmed": {"deadline": "2026-05-15"}},
    }
    assert score(case, "PARTIAL", {"deadline": "May 15, 2026"}, None).correct


def test_expected_stop_code_must_match() -> None:
    case = {
        "id": "x",
        "task_type": "FIND",
        "expect": {"status": "BLOCKED", "confirmed": {}, "stop_code": "POLICY_BUDGET"},
    }
    assert score(case, "BLOCKED", {}, "POLICY_BUDGET").correct
    assert not score(case, "BLOCKED", {}, "NO_CANDIDATES").correct


def test_summary_has_denominators_and_fixture_disclaimer() -> None:
    by_type = {
        "FIND": [Outcome(True, False, "ok"), Outcome(False, True, "false VERIFIED")],
        "NAVIGATE": [Outcome(True, False, "ok")],
    }
    md = summarize(by_type, [0.5, 1.5, 2.0], 3)
    assert "| FIND | 2 | 1 |" in md and "| NAVIGATE | 1 | 1 |" in md
    assert "| total | 3 | 2 |" in md
    assert "false VERIFIED: 1" in md
    assert "p50" in md and "p95" in md and "3 cents" in md
    assert "Fixture benchmark" in md and "not authorized" in md


def test_adversarial_inventory_names_existing_tests() -> None:
    entries = json.loads((REPO / "benchmark" / "adversarial.json").read_text(encoding="utf-8"))
    assert len(entries) >= 20
    assert check_inventory(entries, REPO) == []


def test_check_inventory_reports_a_missing_test() -> None:
    bad = [{"id": "x", "class": "ssrf", "test": "tests/unit/test_fetch.py::test_does_not_exist"}]
    assert check_inventory(bad, REPO) == ["x: tests/unit/test_fetch.py::test_does_not_exist"]


def test_expected_verified_with_wrong_values_is_a_false_verified() -> None:
    case = {"id": "v", "expect": {"status": "VERIFIED", "confirmed": {"fee": "$5"}}}
    out = score(case, "VERIFIED", {"fee": "$50"}, None)
    assert not out.correct and out.false_verified  # verified, but of the wrong fact


def test_check_inventory_rejects_a_skipped_or_xfailed_test(tmp_path: Path) -> None:
    f = tmp_path / "tests" / "unit" / "test_x.py"
    f.parent.mkdir(parents=True)
    f.write_text(
        "import pytest\n\n\n@pytest.mark.skip(reason='later')\ndef test_a() -> None: ...\n\n\n"
        "@pytest.mark.xfail\nasync def test_b() -> None: ...\n\n\ndef test_c() -> None: ...\n",
        encoding="utf-8",
    )
    entries = [{"id": i, "class": "c", "test": f"tests/unit/test_x.py::test_{i}"} for i in "abc"]
    assert check_inventory(entries, tmp_path) == [
        "a: tests/unit/test_x.py::test_a",
        "b: tests/unit/test_x.py::test_b",
    ]


def test_score_accepts_any_listed_status_and_records_the_status() -> None:
    # Live cases: the model picks the success predicate, so VERIFIED or PARTIAL may both be
    # right when the facts match; a false VERIFIED is still VERIFIED with a wrong fact.
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"address": "1 Main St"}}}
    assert score(case, "PARTIAL", {"address": "1 Main St"}, None).correct
    out = score(case, "BLOCKED", {}, None)
    assert (out.correct, out.false_verified, out.status) == (False, False, "BLOCKED")
    assert score(case, "VERIFIED", {"address": "2 Main St"}, None).false_verified


def test_live_summary_reports_status_counts_and_the_set_denominator() -> None:
    by_type = {
        "FIND": [Outcome(True, False, "ok", "VERIFIED"), Outcome(False, False, "x", "BLOCKED")],
        "EXTRACT": [Outcome(True, False, "ok", "PARTIAL")],
    }
    target = {"FIND": 30, "NAVIGATE": 25, "COMPARE": 25, "EXTRACT": 20}
    md = summarize(
        by_type, [1.0, 2.0, 3.0], 3, providers="gemini, tavily", target=target, note="Seed tranche."
    )
    assert "VERIFIED 1" in md and "PARTIAL 1" in md and "BLOCKED 1" in md
    assert "FIND 2/30" in md and "NAVIGATE 0/25" in md and "3 of 100" in md
    assert "gemini, tavily" in md and "Seed tranche." in md and "Fixture benchmark" not in md


def test_live_scoring_matches_a_fact_by_value_when_the_model_named_the_field_differently() -> None:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"adult_fee": "$29.00"}}}
    out = score(case, "VERIFIED", {"adult_admission_price": "$29"}, None)
    assert (out.correct, out.false_verified) == (True, False)


def test_live_scoring_accepts_text_that_contains_the_expected_phrase() -> None:
    case = {
        "expect": {
            "status": ["VERIFIED", "PARTIAL"],
            "confirmed": {"days_open": "Thursday through Monday"},
        }
    }
    out = score(case, "PARTIAL", {"days_open": "Open Thursday through Monday from 9:30 AM"}, None)
    assert out.correct


def test_a_missing_fact_is_incorrect_but_only_a_contradicting_fact_is_a_false_verified() -> None:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"adult_fee": "$29.00"}}}
    missing = score(case, "VERIFIED", {"hours": "9:30 am - 5:00 pm"}, None)
    assert (missing.correct, missing.false_verified) == (
        False,
        False,
    ) and "missing" in missing.reason
    wrong = score(case, "VERIFIED", {"adult_fee": "$25.00"}, None)
    assert (wrong.correct, wrong.false_verified) == (False, True)


def test_renamed_fields_keep_their_identity_so_swapped_facts_are_a_false_verified() -> None:
    case = {
        "expect": {
            "status": ["VERIFIED", "PARTIAL"],
            "confirmed": {"adult_fee": "$29.00", "child_fee": "$23.00"},
        }
    }
    swapped = score(
        case, "VERIFIED", {"adult_ticket_price": "$23", "child_ticket_price": "$29"}, None
    )
    assert (swapped.correct, swapped.false_verified) == (False, True)
    right = score(
        case, "VERIFIED", {"adult_ticket_price": "$29", "child_ticket_price": "$23"}, None
    )
    assert right.correct


def test_a_contradiction_after_a_missing_fact_still_counts_as_false_verified() -> None:
    case = {
        "expect": {
            "status": ["VERIFIED", "PARTIAL"],
            "confirmed": {"adult_fee": "$29.00", "child_fee": "$23.00"},
        }
    }
    out = score(case, "VERIFIED", {"child_fee": "$99"}, None)
    assert (out.correct, out.false_verified) == (False, True)
    assert "adult_fee" in out.reason and "child_fee" in out.reason


def test_negated_or_single_word_text_must_match_exactly() -> None:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"admission": "free"}}}
    assert score(case, "VERIFIED", {"admission": "Free"}, None).correct
    negated = score(case, "VERIFIED", {"admission": "not free"}, None)
    assert (negated.correct, negated.false_verified) == (False, True)
    case2 = {
        "expect": {
            "status": ["VERIFIED", "PARTIAL"],
            "confirmed": {"days_open": "Thursday through Monday"},
        }
    }
    assert not score(
        case2, "VERIFIED", {"days_open": "closed Thursday through Monday"}, None
    ).correct
