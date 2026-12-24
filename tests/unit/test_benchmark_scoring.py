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
