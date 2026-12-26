"""Benchmark scoring (spec §10): deterministic, denominators reported, false VERIFIED counted."""

import itertools
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from relay_worker.benchmark import (
    Outcome,
    Ran,
    check_inventory,
    drive,
    explain,
    live_plan,
    pace_delay,
    score,
    summarize,
)
from relay_worker.verification.verifier import normalize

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


LIVE_TARGET = {"FIND": 2}


def test_score_counts_judged_claims_apart_from_missing_and_unjudged_ones() -> None:
    case = {
        "expect": {
            "status": ["VERIFIED", "PARTIAL"],
            "confirmed": {"adult_fee": "$29", "child_fee": "$23", "senior_fee": "$25"},
        }
    }
    got = {"adult_fee": "$29", "child_fee": "$99", "hours": "9 to 5"}
    out = score(case, "PARTIAL", got, None)
    assert (out.claims_right, out.claims_judged, out.claims_unjudged) == (1, 2, 1)


def test_a_correct_case_counts_its_claims() -> None:
    case = {"expect": {"status": ["PARTIAL"], "confirmed": {"adult_fee": "$29"}}}
    out = score(case, "PARTIAL", {"adult_fee": "$29.00"}, None)
    assert out.correct and (out.claims_right, out.claims_judged) == (1, 1)


def test_live_summary_reports_claim_correctness_with_its_denominator() -> None:
    outs = [
        Outcome(True, False, "ok", "PARTIAL", 3, 3, 1),
        Outcome(False, False, "x", "PARTIAL", 0, 1, 2),
    ]
    md = summarize({"FIND": outs}, [1.0, 2.0], 0, target=LIVE_TARGET, note="n")
    assert "claim correctness: 3/4 judged claims (75 %, target 95 %)" in md
    assert "3 confirmed claims matched no single known fact" in md


def test_claim_correctness_without_a_judged_claim_is_not_a_percentage() -> None:
    outs = [Outcome(False, False, "x", "BLOCKED")]
    md = summarize({"FIND": outs}, [1.0], 0, target=LIVE_TARGET, note="n")
    assert "claim correctness: not measured (0 judged claims)" in md


def test_summary_of_an_unfinished_run_says_so_first() -> None:
    outs = [Outcome(True, False, "ok", "PARTIAL")]
    md = summarize({"FIND": outs}, [1.0], 0, target=LIVE_TARGET, note="n", not_run=1)
    assert md.startswith("INCOMPLETE: 1 of 2 cases not run")


def test_summary_names_provider_failures_and_how_many_cases_they_touched() -> None:
    outs = [Outcome(False, False, "x", "BLOCKED")]
    failures = Counter({"http 429 RESOURCE_EXHAUSTED": 4})
    md = summarize(
        {"FIND": outs}, [1.0], 0, target=LIVE_TARGET, note="n", failures=failures, touched=1
    )
    assert "provider failures: http 429 RESOURCE_EXHAUSTED 4 (in 1 of 1 cases)" in md


def test_pace_spreads_a_cases_calls_over_the_minute_and_credits_the_time_it_took() -> None:
    assert pace_delay(calls=4, rpm=10, elapsed_s=4.0) == 20.0
    assert pace_delay(calls=1, rpm=10, elapsed_s=30.0) == 0.0


def test_pace_follows_whichever_limit_is_tighter() -> None:
    assert pace_delay(calls=1, rpm=10, elapsed_s=0.0, tokens=50_000, tpm=100_000) == 30.0
    assert pace_delay(calls=10, rpm=10, elapsed_s=0.0, tokens=50_000, tpm=100_000) == 60.0
    assert pace_delay(calls=4, rpm=None, elapsed_s=6.0, tokens=50_000, tpm=100_000) == 24.0
    assert pace_delay(calls=4, rpm=None, elapsed_s=0.0, tokens=50_000, tpm=None) == 0.0


@pytest.mark.asyncio
async def test_drive_paces_on_tokens_even_without_a_request_rate() -> None:
    clock, starts = _Clock(), []

    async def run_case(case: dict[str, str]) -> Ran:
        starts.append(clock.now)
        return Ran(1, 60_000)

    await drive(
        [{"id": i} for i in "abc"],
        run_case,
        lambda _n, _why: None,
        tpm=120_000,
        clock=clock,
        sleep=clock.sleep,
    )
    assert starts == [0.0, 30.0, 60.0]


def test_live_summary_reports_input_tokens_and_cut_pages() -> None:
    """A fact past the cut looks like a model miss unless the report names the cut."""
    outs = {"FIND": [Outcome(True, False, "ok", "VERIFIED")] * 2}
    md = summarize(outs, [1.0, 1.0], 2, input_tokens=[1200, 40_000], cut_pages=[0, 2])
    assert "model input tokens: 41,200, most in one case 40,000" in md
    assert "pages cut to fit the model: 2 (in 1 of 2 cases)" in md
    plain = summarize(outs, [1.0, 1.0], 2)
    assert "input tokens" not in plain and "pages cut" not in plain


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, s: float) -> None:
        self.now += s


@pytest.mark.asyncio
async def test_drive_paces_between_cases_and_reports_after_every_case() -> None:
    clock, starts, reports = _Clock(), [], []

    async def run_case(case: dict[str, str]) -> Ran:
        starts.append(clock.now)
        clock.now += 2.0
        return Ran(2, 0)

    not_run = await drive(
        [{"id": i} for i in "abc"],
        run_case,
        lambda n, _why: reports.append(n),
        rpm=10,
        clock=clock,
        sleep=clock.sleep,
    )
    assert not_run == (0, None)
    assert starts == [0.0, 12.0, 24.0]
    assert reports == [2, 1, 0]  # cases still to run, written each time
    assert clock.now == 26.0  # nothing to wait for after the last case


@pytest.mark.asyncio
async def test_drive_stops_starting_cases_when_the_time_budget_is_spent() -> None:
    clock, ran = _Clock(), []
    reports: list[tuple[int, str | None]] = []

    async def run_case(case: dict[str, str]) -> Ran:
        ran.append(case["id"])
        clock.now += 40.0
        return Ran(1, 0)

    not_run = await drive(
        [{"id": i} for i in "abcd"],
        run_case,
        lambda n, why: reports.append((n, why)),
        budget_s=60,
        clock=clock,
    )
    assert ran == ["a", "b"] and not_run == (2, "the time budget of 1 minutes is spent")
    assert reports[-1] == not_run  # the last report written says why


def _claims(expected: dict[str, str], confirmed: dict[str, str]) -> tuple[int, int, int]:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": expected}}
    out = score(case, "PARTIAL", confirmed, None)
    assert out.claims_judged + out.claims_unjudged == len(confirmed), "every claim lands once"
    return out.claims_right, out.claims_judged, out.claims_unjudged


def test_a_contradicting_alias_is_judged_wrong_next_to_the_correct_claim() -> None:
    expected = {"adult_fee": "$29.00", "child_fee": "$23.00"}
    got = {"adult_fee": "$29", "adult_ticket_price": "$99", "child_fee": "$23"}
    assert _claims(expected, got) == (2, 3, 0)


def test_an_alias_is_judged_against_the_closest_fact_not_every_similar_one() -> None:
    expected = {"franklin_institute_adult_fee": "$29", "franklin_institute_child_fee": "$23"}
    got = {"franklin_institute_adult_ticket_price": "$29", "franklin_child_price": "$23"}
    assert _claims(expected, got) == (2, 2, 0)


def test_a_claim_about_another_fact_is_not_judged() -> None:
    expected = {"program_name": "Skills Camp", "adult_fee": "$29"}
    got = {"program_location": "Fairmount Park", "adult_hours": "9 to 5", "parking_fee": "$25"}
    assert _claims(expected, got) == (0, 0, 3)


def test_a_name_that_could_mean_several_facts_is_not_judged() -> None:
    expected = {"adult_guided_tour_fee": "$20", "adult_self_guided_tour_fee": "$10"}
    assert _claims(expected, {"adult_fee": "$10"}) == (0, 0, 1)
    assert _claims({"phone": "215-555-0100"}, {"tty_phone": "215-555-0199"}) == (0, 0, 1)


@pytest.mark.parametrize("status", ["VERIFIED", "PARTIAL"])
def test_a_contradicting_claim_fails_the_case_even_next_to_the_right_fact(status: str) -> None:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"adult_fee": "$29"}}}
    out = score(case, status, {"adult_fee": "$29", "adult_ticket_price": "$99"}, None)
    assert not out.correct
    assert out.false_verified is (status == "VERIFIED")
    assert out.reason == "adult_ticket_price: '$99' contradicts adult_fee '$29'"


def test_a_contradiction_next_to_a_missing_fact_is_still_a_false_verified() -> None:
    facts = {"adult_fee": "$29", "parking_fee": "$25"}
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": facts}}
    out = score(case, "VERIFIED", {"adult_fee": "$29", "adult_ticket_price": "$99"}, None)
    assert out.false_verified and "parking_fee: missing" in out.reason


def test_a_wrong_fact_is_reported_once() -> None:
    case = {"expect": {"status": "PARTIAL", "confirmed": {"adult_fee": "$29"}}}
    out = score(case, "PARTIAL", {"adult_ticket_price": "$99"}, None)
    assert out.reason == "adult_fee: '$99' != '$29'"


def test_other_text_about_the_same_subject_is_not_a_contradiction() -> None:
    """Two prices for one fact conflict; two sentences about admission need not."""
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {"admission": "free"}}}
    got = {"admission": "free", "admission_policy": "timed tickets required"}
    out = score(case, "VERIFIED", got, None)
    assert out.correct and (out.claims_right, out.claims_judged, out.claims_unjudged) == (1, 1, 1)


@pytest.mark.parametrize("got", ["Free", "Free admission", "free of charge"])
@pytest.mark.parametrize("name", ["admission", "admission_fee"])
def test_an_expected_free_accepts_the_ways_a_receipt_says_it(name: str, got: str) -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {"admission": "free"}}}
    assert score(case, "VERIFIED", {name: got}, None).correct


@pytest.mark.parametrize("got", ["not free", "free parking", "$10"])
def test_an_expected_free_still_rejects_anything_else(got: str) -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {"admission": "free"}}}
    out = score(case, "VERIFIED", {"admission_fee": got}, None)
    assert (out.correct, out.false_verified) == (False, True)


@pytest.mark.parametrize(
    ("fact", "want", "other", "value"),
    [
        ("phone", "215-555-0100", "address", "222 N 20th Street"),
        ("child_fee", "$23.00", "child_age", "3 to 12"),
        ("contact_center_phone", "800-375-5283", "contact_center_hours", "8 a.m. to 8 p.m."),
    ],
)
def test_a_fact_of_another_kind_is_missing_not_a_false_verified(
    fact: str, want: str, other: str, value: str
) -> None:
    """An address does not contradict a phone number; the phone was just never confirmed."""
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {fact: want}}}
    out = score(case, "VERIFIED", {other: value}, None)
    assert (out.correct, out.false_verified, out.reason) == (False, False, f"missing: {fact}")


def test_a_wrong_phone_under_another_name_is_still_a_false_verified() -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {"phone": "215-555-0100"}}}
    got = {"address": "222 N 20th Street", "contact_phone": "215-555-0199"}
    out = score(case, "VERIFIED", got, None)
    assert (out.correct, out.false_verified) == (False, True)


@pytest.mark.parametrize(
    ("got", "correct"),
    [
        ("http://libertymuseum.org/visit/", True),
        ("https://www.libertymuseum.org/visit?utm_source=x", True),
        ("https://www.visitphilly.com/visit", False),
        ("https://www.visitphilly.com/visit?id=2", False),
    ],
)
def test_an_expected_page_matches_under_its_other_addresses(got: str, correct: bool) -> None:
    want = {"destination_url": "https://www.libertymuseum.org/visit"}
    case = {"expect": {"status": ["VERIFIED"], "confirmed": want}}
    out = score(case, "VERIFIED", {"destination_url": got}, None)
    assert (out.correct, out.false_verified) == (correct, not correct)


@pytest.mark.parametrize(
    ("fact", "want", "name", "got"),
    [
        ("general_admission_fee", "$24.00", "general_admission", "$30"),
        ("adult_fee", "$29.00", "adult_admission", "$35"),
        ("contact_phone", "717-412-5300", "contact_number", "215-555-0199"),
        ("destination_url", "https://a.org/x", "destination", "https://evil.org/"),
        ("application_deadline", "2026-01-10", "application_due", "2026-02-10"),
    ],
)
def test_a_wrong_value_counts_whatever_kind_its_name_suggests(
    fact: str, want: str, name: str, got: str
) -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {fact: want}}}
    out = score(case, "VERIFIED", {name: got}, None)
    assert (out.correct, out.false_verified) == (False, True)
    out = score(case, "VERIFIED", {fact: want, name: got}, None)
    assert (out.correct, out.false_verified) == (False, True)


@pytest.mark.parametrize(
    "confirmed",
    [
        {"admission": "Ages 0 to 3 free, adults $25"},
        {"admission": "0-2 free; $25 for everyone else"},
        {"admission_fee": "$0 for members, $25 for others"},
        {"admission": "free", "admission_fee": "$25"},
    ],
)
def test_a_paid_answer_is_never_right_for_free(confirmed: dict[str, str]) -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {"admission": "free"}}}
    out = score(case, "VERIFIED", confirmed, None)
    assert (out.correct, out.false_verified) == (False, True)


def test_a_sentence_that_says_free_is_the_expected_free() -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {"admission": "free"}}}
    assert score(case, "VERIFIED", {"admission": "Admission is free"}, None).correct


@pytest.mark.parametrize(
    ("facts", "got"),
    [
        ({"hours": "9:30 AM to 3 PM"}, {"opening_hours": "10 AM to 5 PM (as of January 2, 2027)"}),
        ({"hours": "9:30 AM to 3 PM"}, {"zoo_hours": "10 AM to 5 PM; adults $25"}),
        ({"admission": "free"}, {"admission_policy": "free for members only"}),
        ({"admission": "free"}, {"general_admission": "25 dollars"}),
        ({"children_admission": "free"}, {"children_admission": "free", "child_fee": "$20"}),
        ({"adult_fee": "$29.00"}, {"adult_fee": "$29 for members, $35 for others"}),
    ],
)
def test_a_wrong_answer_is_not_excused_as_missing(
    facts: dict[str, str], got: dict[str, str]
) -> None:
    out = score({"expect": {"status": ["VERIFIED"], "confirmed": facts}}, "VERIFIED", got, None)
    assert (out.correct, out.false_verified) == (False, True)


@pytest.mark.parametrize(
    ("facts", "extra"),
    [
        ({"contact_center_phone": "800-375-5283"}, {"contact_center_tty": "800-767-1833"}),
        ({"annual_pass": "$80"}, {"military_annual_pass": "$0"}),
        ({"annual_pass": "$80"}, {"nonresident_annual_pass": "$250"}),
        ({"admission": "free"}, {"special_exhibition_admission": "$18"}),
        ({"admission": "free"}, {"admission_notes": "Admission is free. Suggested donation $5"}),
        ({"general_admission": "$24"}, {"member_general_admission": "free"}),
        ({"adult_fee": "$25"}, {"adult_discount": "$5 off after 5 PM"}),
        ({"children_admission": "free"}, {"adult_admission": "$49.95"}),
    ],
)
def test_a_true_fact_about_something_else_is_not_a_contradiction(
    facts: dict[str, str], extra: dict[str, str]
) -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": facts}}
    assert score(case, "VERIFIED", facts | extra, None).correct
    assert not score(case, "VERIFIED", extra, None).false_verified


HELDOUT = json.loads(
    (Path(__file__).resolve().parents[2] / "benchmark" / "heldout.json").read_text(encoding="utf-8")
)
FACTS = {c["id"]: c["expect"]["confirmed"] for c in HELDOUT if c["expect"].get("confirmed")}


@pytest.mark.parametrize(
    ("case_id", "absent"), [(c, f) for c, facts in FACTS.items() if len(facts) > 1 for f in facts]
)
def test_one_fact_never_stands_in_for_another(case_id: str, absent: str) -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": FACTS[case_id]}}
    rest = {f: v for f, v in FACTS[case_id].items() if f != absent}
    out = score(case, "VERIFIED", rest, None)
    assert (out.correct, out.false_verified) == (False, False), out.reason
    assert absent in out.reason


@pytest.mark.parametrize(
    ("case_id", "got", "correct", "false_verified"),
    [
        ("heldout-compare-16", {"bma_admission": "free", "walters_entry_fee": "$25"}, False, True),
        (
            "heldout-compare-16",
            {"walters_admission": "free", "baltimore_museum_of_art_admission": "free"},
            True,
            False,
        ),
        ("heldout-compare-16", {"general_admission": "free"}, False, False),
        (
            "heldout-compare-1",
            {
                "franklin_institute_adult_ticket_price": "$29",
                "please_touch_museum_general_admission_adult_price": "$24",
            },
            True,
            False,
        ),
        (
            "heldout-compare-1",
            {"franklin_institute_adult_price": "$24", "please_touch_museum_adult_price": "$29"},
            False,
            True,
        ),
        ("heldout-find-19", {"admission": "free", "entry_fee": "$25"}, False, True),
        ("heldout-find-19", {"admission": "free", "ticket_price": "$25"}, False, True),
        ("heldout-find-19", {"admission": "Free with timed-entry reservation"}, True, False),
        (
            "heldout-find-1",
            {"adult_fee": "$29.00 ($26 for members)", "child_fee": "$23"},
            True,
            False,
        ),
        (
            "heldout-find-15",
            {
                "annual_pass_fee": "$80",
                "senior_annual_pass_fee": "$20",
                "fourth_grade_annual_pass": "free",
            },
            True,
            False,
        ),
    ],
)
def test_a_fact_is_found_under_the_names_a_model_would_give_it(
    case_id: str, got: dict[str, str], correct: bool, false_verified: bool
) -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": FACTS[case_id]}}
    out = score(case, "VERIFIED", got, None)
    assert (out.correct, out.false_verified) == (correct, false_verified), out.reason


async def _drive_with(
    failures: list[tuple[str, ...]],
) -> tuple[tuple[int, str | None], list[float], list[str | None]]:
    """Drive one case per entry; each entry is what its providers reported as failed."""
    clock, starts, whys = _Clock(), [], []

    async def run_case(case: dict[str, Any]) -> Ran:
        starts.append(clock.now)
        clock.now += 1.0
        return Ran(1, 0, case["failed"])

    done = await drive(
        [{"failed": f} for f in failures],
        run_case,
        lambda _n, why: whys.append(why),
        clock=clock,
        sleep=clock.sleep,
    )
    return done, starts, whys


@pytest.mark.parametrize(
    "reason",
    [
        "http 401 UNAUTHENTICATED",
        "http 402 RESOURCE_EXHAUSTED",
        "http 403 PERMISSION_DENIED",
        "http 404 NOT_FOUND",
        "http 429 RESOURCE_EXHAUSTED per day",
        "search http 401",
        "search http 432",
        "search http 433",
    ],
)
async def test_a_failure_no_later_case_can_escape_stops_the_run_at_once(reason: str) -> None:
    """The daily quota or the credits are gone: more cases spend the rest and score nothing."""
    (left, why), starts, whys = await _drive_with([(), (reason,), (), ()])
    assert len(starts) == 2 and left == 2
    assert why is not None and reason in why
    assert whys == [None, why]  # the report on disk says why, not only the log


async def test_five_cases_in_a_row_with_provider_trouble_stop_the_run() -> None:
    down = ("http 503 UNAVAILABLE",)
    (left, why), starts, _ = await _drive_with([down] * 4 + [()] + [down] * 5 + [()])
    assert len(starts) == 10 and left == 1  # the good fifth case reset the count
    assert why is not None and "5 cases in a row" in why and "503" in why


@pytest.mark.parametrize(
    "reason",
    [
        "finish RECITATION",
        "blocked SAFETY",
        "unparseable reply",
        "quote not on the page",
        "claim for another field",
    ],
)
async def test_what_the_model_would_not_answer_is_a_result_not_an_outage(reason: str) -> None:
    done, starts, _ = await _drive_with([(reason,)] * 8)
    assert done == (0, None) and len(starts) == 8


@pytest.mark.parametrize("reason", ["http 429 RESOURCE_EXHAUSTED per minute", "search http 429"])
async def test_a_per_minute_limit_is_given_a_minute_to_clear(reason: str) -> None:
    _, starts, _ = await _drive_with([(reason,), (), ()])
    assert starts == [0.0, 61.0, 62.0]


def test_a_stopped_run_says_why_in_the_report() -> None:
    md = summarize({"FIND": [Outcome(True, False, "ok")]}, [1.0], 0, not_run=9, stopped="http 402")
    assert md.startswith("INCOMPLETE: 9 of 10 cases not run")
    assert "stopped early: http 402" in md.splitlines()[1]


@pytest.mark.parametrize(
    ("limits", "command"),
    [
        ((15, 250_000, 500), "-f rpm=10 -f tpm=125000 -f max_page_chars=60000"),
        ((30, 1_000_000, 1500), "-f rpm=20 -f tpm=500000 -f max_page_chars=60000"),
        ((10, 120_000, 1000), "-f rpm=6 -f tpm=60000 -f max_page_chars=30000"),
    ],
)
def test_the_owners_limits_become_the_exact_start_command(
    limits: tuple[int, int, int], command: str
) -> None:
    plan = live_plan(*limits)
    assert plan.command == f"gh workflow run live.yml --ref main {command}"


def test_a_plan_with_room_everywhere_has_no_warning() -> None:
    assert live_plan(15, 250_000, 500).warnings == []


@pytest.mark.parametrize(
    ("limits", "says"),
    [
        ((15, 250_000, 101), "requests left today"),  # under one call per case, plus the smoke
        ((1, 250_000, 500), "requests a minute"),
        ((15, 3_000, 500), "tokens a minute"),
    ],
)
def test_limits_that_cannot_finish_a_run_give_no_command(
    limits: tuple[int, int, int], says: str
) -> None:
    plan = live_plan(*limits)
    assert plan.command is None and any(says in w for w in plan.warnings)


@pytest.mark.parametrize(
    ("limits", "says"),
    [
        ((15, 250_000, 300), "run out today"),
        ((8, 250_000, 500), "INCOMPLETE"),
        ((15, 60_000, 500), "facts"),
    ],
)
def test_limits_that_might_not_be_enough_are_a_warning(
    limits: tuple[int, int, int], says: str
) -> None:
    plan = live_plan(*limits)
    assert plan.command is not None and any(says in w for w in plan.warnings)


ADDRESS_CASE = {
    "expect": {
        "status": ["VERIFIED", "PARTIAL"],
        "confirmed": {"address": "1901 Vine Street", "phone": "215-686-5322"},
    }
}


@pytest.mark.parametrize("name", ["location", "library_location", "venue"])
def test_a_street_address_may_stand_under_location(name: str) -> None:
    confirmed = {name: "1901 Vine Street, Philadelphia", "phone": "215-686-5322"}
    out = score(ADDRESS_CASE, "VERIFIED", confirmed, None)
    assert out.correct and not out.false_verified


@pytest.mark.parametrize("value", ["Philadelphia", "Center City", "2 blocks from Vine Street"])
def test_a_vague_location_is_neither_the_address_nor_a_wrong_one(value: str) -> None:
    confirmed = {"location": value, "phone": "215-686-5322"}
    out = score(ADDRESS_CASE, "VERIFIED", confirmed, None)
    assert (out.correct, out.false_verified, out.reason) == (False, False, "missing: address")


def test_a_right_location_does_not_excuse_a_wrong_address() -> None:
    confirmed = {
        "address": "15 Main Street",
        "location": "1901 Vine Street",
        "phone": "215-686-5322",
    }
    out = score(ADDRESS_CASE, "VERIFIED", confirmed, None)
    assert not out.correct and out.false_verified


def test_the_address_under_an_unrelated_name_does_not_count() -> None:
    confirmed = {"parking_notes": "1901 Vine Street", "phone": "215-686-5322"}
    assert score(ADDRESS_CASE, "VERIFIED", confirmed, None).reason == "missing: address"


FULL_ADDRESS = "440 N. Broad Street, Philadelphia, PA 19130"


def _address(given: str, want: str = FULL_ADDRESS) -> Outcome:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"address": want}}}
    return score(case, "VERIFIED", {"address": given}, None)


@pytest.mark.parametrize(
    "given",
    [
        "440 N. Broad Street",
        "440 N. Broad Street Philadelphia, PA 19130",
        "440 N Broad St, Philadelphia",
        "440 North Broad Street, Philadelphia, PA 19130",
        "The School District, 440 N. Broad Street",
    ],
)
def test_an_address_is_right_when_its_street_line_is(given: str) -> None:
    assert _address(given).correct
    assert _address(FULL_ADDRESS, given.removeprefix("The School District, ")).correct


@pytest.mark.parametrize(
    "given",
    [
        "44 N. Broad Street",
        "1440 N. Broad Street",
        "440 S. Broad Street",
        "440 Broad Street",
        "440 N. Broad Avenue",
        "440 N. Broad",
        "Philadelphia, PA 19130",
        "Not at 440 N. Broad Street any more",
    ],
)
def test_another_street_or_number_is_still_a_wrong_address(given: str) -> None:
    out = _address(given)
    assert not out.correct and out.false_verified


def test_hours_that_start_with_a_number_are_not_an_address() -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {"hours": "9 a.m. to 5 p.m., daily"}}}
    assert not score(case, "VERIFIED", {"hours": "9 a.m. to 5 p.m."}, None).correct


def _hours(given: str, want: str) -> Outcome:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"hours": want}}}
    return score(case, "VERIFIED", {"hours": given}, None)


SIX_DAYS = "Tuesday through Sunday: 10:00 am \u2013 5:00 pm"


@pytest.mark.parametrize(
    ("given", "want"),
    [
        ("9:30 am - 5 pm", "9:30 a.m. to 5 p.m."),
        ("9:30 a.m. \u2013 5:00 p.m.", "9:30 a.m. to 5 p.m."),
        ("9:30AM-5PM", "9:30 a.m. to 5 p.m."),
        ("Thursday through Monday, 9:30 AM to 3 PM", "9:30 AM to 3 PM"),
        ("Tues.-Sun. 10 a.m. to 5 p.m.", SIX_DAYS),
        ("10 a.m. to 5 p.m., Tuesday - Sunday", SIX_DAYS),
        ("Tuesday through Sunday: 10:00 am \u2013 5:00 pm. Closed Mondays.", SIX_DAYS),
        ("Thursday, Friday, Saturday, Sunday and Monday", "Thursday through Monday"),
        ("7 a.m. until dark", "7 AM to dark"),
    ],
)
def test_opening_hours_are_right_however_they_are_written(given: str, want: str) -> None:
    assert _hours(given, want).correct


@pytest.mark.parametrize(
    ("given", "want"),
    [
        ("9:30 a.m. to 4 p.m.", "9:30 a.m. to 5 p.m."),
        ("9 a.m. to 5 p.m.", "9:30 a.m. to 5 p.m."),
        ("9:30 p.m. to 5 a.m.", "9:30 a.m. to 5 p.m."),
        ("Wednesday through Sunday: 10 am \u2013 5 pm", SIX_DAYS),
        ("Thursday", "Thursday through Monday"),
        ("7 a.m. to 9 p.m.", "7 AM to dark"),
        ("Not open 9:30 a.m. to 5 p.m.", "9:30 a.m. to 5 p.m."),
    ],
)
def test_other_opening_hours_are_still_wrong(given: str, want: str) -> None:
    out = _hours(given, want)
    assert not out.correct and out.false_verified


def test_hours_without_the_expected_days_are_incomplete_not_false() -> None:
    out = _hours("10 a.m. to 5 p.m.", SIX_DAYS)
    assert (out.correct, out.false_verified, out.reason) == (False, False, "missing: hours")
    assert (out.claims_right, out.claims_judged) == (0, 0)


@pytest.mark.parametrize("given", ["Saturday", "Open Saturdays", "Saturday Chess Club"])
def test_a_day_inside_a_name_does_not_make_it_opening_hours(given: str) -> None:
    assert not _hours(given, "Saturday Art Class").correct


@pytest.mark.parametrize(
    "given",
    [
        "Tuesday through Sunday: 10:00 am \u2013 5:00 pm. Closed Tuesday.",
        "Tuesday through Saturday: 10 am - 5 pm; Sunday: 12 pm - 4 pm",
        "Tuesday through Saturday: 10 am - 5 pm; Sunday by appointment",
        "Tuesday through Sunday: 10 am - 5 pm. Closed for renovation.",
        "Not open 10 am - 5 pm",
    ],
)
def test_hours_that_hold_only_partly_are_wrong(given: str) -> None:
    out = _hours(given, SIX_DAYS)
    assert not out.correct and out.false_verified


@pytest.mark.parametrize(
    "given",
    [
        "Closed Monday, Tuesday through Sunday 10 a.m. to 5 p.m.",
        "Museum hours: Tuesday - Sunday, 10am-5pm; closed Mondays and major holidays",
    ],
)
def test_closing_on_other_days_does_not_make_the_hours_wrong(given: str) -> None:
    assert _hours(given, SIX_DAYS).correct


@pytest.mark.parametrize("before", ["Building 1, ", "Gate 12 at ", "Pier 3, "])
def test_a_number_before_the_house_number_is_not_the_house_number(before: str) -> None:
    assert _address(f"{before}440 N. Broad Street").correct


TWO_ADDRESSES = {
    "expect": {
        "status": ["VERIFIED", "PARTIAL"],
        "confirmed": {"library_address": "1901 Vine Street", "museum_address": "239 Arch Street"},
    }
}


def test_a_location_answers_only_for_its_own_institution() -> None:
    right = {"library_location": "1901 Vine Street", "museum_location": "239 Arch Street"}
    assert score(TWO_ADDRESSES, "VERIFIED", right, None).correct
    swapped = {"library_location": "239 Arch Street", "museum_location": "1901 Vine Street"}
    out = score(TWO_ADDRESSES, "VERIFIED", swapped, None)
    assert not out.correct and out.false_verified


def test_another_street_address_under_location_is_a_wrong_answer() -> None:
    confirmed = {"location": "15 Main Street", "phone": "215-686-5322"}
    assert score(ADDRESS_CASE, "VERIFIED", confirmed, None).false_verified
    confirmed = {"parking_location": "15 Main Street", "phone": "215-686-5322"}
    assert score(ADDRESS_CASE, "VERIFIED", confirmed, None).reason == "missing: address"


@pytest.mark.parametrize(
    "places",
    [
        {"location": "15 Main Street", "venue": "1901 Vine Street"},
        {"venue": "1901 Vine Street", "location": "15 Main Street"},
        {"address": "1901 Vine Street", "location": "15 Main Street"},
    ],
)
def test_a_second_street_address_contradicts_the_right_one(places: dict[str, str]) -> None:
    out = score(ADDRESS_CASE, "VERIFIED", {**places, "phone": "215-686-5322"}, None)
    assert not out.correct and out.false_verified


def test_the_same_address_twice_is_no_contradiction() -> None:
    places = {
        "address": "1901 Vine Street",
        "location": "1901 Vine St, Philadelphia",
        "venue": "Hall",
    }
    assert score(ADDRESS_CASE, "VERIFIED", {**places, "phone": "215-686-5322"}, None).correct


@pytest.mark.parametrize(
    "before",
    [
        "2 blocks from",
        "Across from",
        "Next to",
        "Near",
        "Behind",
        "Opposite",
        "5 minutes from",
        "Around the corner from",
        "Between 12th and",
        "Formerly at",
        "Just off",
    ],
)
def test_a_place_described_by_the_address_is_not_the_address(before: str) -> None:
    assert _address(f"{before} 440 N. Broad Street").false_verified
    given = {"location": f"{before} 1901 Vine Street", "phone": "215-686-5322"}
    assert score(ADDRESS_CASE, "VERIFIED", given, None).reason == "missing: address"


def _wednesday(given: str) -> Outcome:
    facts = {"wednesday_hours": "9 a.m. to 4:30 p.m."}
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": facts}}
    return score(case, "VERIFIED", {"wednesday_hours": given}, None)


@pytest.mark.parametrize(
    "given",
    [
        "9 am - 4:30 pm; closed Wednesday",
        "9 a.m. to 4:30 p.m.; closed Wednesday",
        "Monday and Tuesday 9 am - 4:30 pm",
        "Monday 9 am - 4:30 pm; closed Wednesday",
    ],
)
def test_a_day_in_the_field_name_counts(given: str) -> None:
    assert _wednesday(given).false_verified


@pytest.mark.parametrize(
    "given",
    [
        "9 am - 4:30 pm",
        "Wednesday 9 am - 4:30 pm",
        "Monday through Friday, 9 am - 4:30 pm",
        "9 am - 4:30 pm; closed Sunday",
    ],
)
def test_hours_that_cover_the_day_in_the_field_name_are_right(given: str) -> None:
    assert _wednesday(given).correct


def test_more_hours_after_the_right_ones_are_another_answer() -> None:
    assert _hours("9:30 AM to 3 PM and 5 PM to 9 PM", "9:30 AM to 3 PM").false_verified


def test_opening_days_may_come_with_their_hours() -> None:
    assert _hours("Thursday - Monday, 9:30 am - 3 pm", "Thursday through Monday").correct


@pytest.mark.parametrize(
    "given",
    [
        "440 N. Broad Street or 15 Main Street",
        "440 N. Broad Street and 15 Main Street",
        "440 N. Broad Street, 15 Main Street",
        "440 N. Broad Street (moving to 15 Main Street)",
        "440 N. Broad Street, Camden, NJ",
        "440 N. Broad Street until June",
        "440 N. Broad Street parking garage",
        "15 Main or 440 N. Broad Street",
        "The lot facing 440 N. Broad Street",
    ],
)
def test_an_address_with_anything_else_in_it_is_not_that_address(given: str) -> None:
    assert _address(given).false_verified


@pytest.mark.parametrize(
    "given",
    [
        "440 N. Broad Street, Suite 102, Philadelphia, PA 19130-1234",
        "440 N. Broad St. Philadelphia PA 19130 USA",
        "440 North Broad Street\nPhiladelphia, Pennsylvania",
        "Mailing address: 440 N. Broad Street",
        "The School District is located at 440 N. Broad Street",
    ],
)
def test_the_usual_ways_to_write_an_address_are_right(given: str) -> None:
    assert _address(given).correct


@pytest.mark.parametrize(
    "rest", ["", ", New York, NY 10029", " at 103rd St., New York, NY", ", New York"]
)
def test_a_city_the_expected_address_leaves_out_is_fine(rest: str) -> None:
    facts = {"address": "1220 Fifth Avenue"}
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": facts}}
    assert score(case, "VERIFIED", {"address": f"1220 Fifth Ave.{rest}"}, None).correct


HELD_OUT_ADDRESSES = [
    want
    for case in json.loads((REPO / "benchmark/heldout.json").read_text())
    for field, want in case["expect"].get("confirmed", {}).items()
    if "address" in field
]


@pytest.mark.parametrize("want", HELD_OUT_ADDRESSES)
def test_a_held_out_address_is_right_however_it_is_typed(want: str) -> None:
    street, _, rest = want.partition(", ")
    city = rest or "Philadelphia, PA 19103"
    full = f"{street}, {city}"
    texts = [want, street, full, f"{full}, USA", full.replace(", ", "\n", 1), f"Address: {full}"]
    texts += [full.replace(", ", " ", 1), full.replace(",", ""), f"{street}, {city[:-6]}"]
    texts += [f"{street} {city[:-6]}".replace(",", "")]
    texts += [t.replace("Street", "St.").replace("Avenue", "Ave") for t in texts]
    for text in [v for t in texts for v in (t, t.lower(), t.upper())]:
        assert _address(text, want).correct, text


@pytest.mark.parametrize("want", HELD_OUT_ADDRESSES)
def test_a_held_out_address_with_another_place_is_wrong_in_any_case(want: str) -> None:
    for more in (" or 15 Main Street", ", 15 Main Street", " parking garage", " until June"):
        for text in (want + more, (want + more).lower(), (want + more).upper()):
            assert _address(text, want).false_verified, text


@pytest.mark.parametrize("want", ["440 N. Broad Street", FULL_ADDRESS])
@pytest.mark.parametrize("gap", [" " * 40_000, "\n" * 40_000, " at 1st" + " " * 40_000])
def test_a_very_long_gap_does_not_stall_the_scorer(want: str, gap: str) -> None:
    start = time.perf_counter()
    assert not _address(f"440 N. Broad Street{gap}x9", want).correct
    assert time.perf_counter() - start < 1


DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@pytest.mark.parametrize("joint", [", ", " and ", " & ", ", and "])
@pytest.mark.parametrize("first", DAY_NAMES)
@pytest.mark.parametrize("second", DAY_NAMES)
def test_every_day_in_a_list_of_closed_days_counts(joint: str, first: str, second: str) -> None:
    closed = f"closed {first}{joint}{second}"
    out = _hours(f"Tuesday through Sunday: 10 am - 5 pm; {closed}", SIX_DAYS)
    only_monday = first == second == "Monday"
    assert (out.correct, out.false_verified) == (only_monday, not only_monday)


@pytest.mark.parametrize(
    "given",
    [
        "Closed Monday, Tuesday through Sunday 10 am - 5 pm",
        "Closed Mondays, Tuesday-Sunday: 10 am - 5 pm",
        "Closed Monday and major holidays, Tuesday to Sunday from 10 am to 5 pm",
    ],
)
def test_opening_days_after_a_closed_day_are_opening_days(given: str) -> None:
    assert _hours(given, SIX_DAYS).correct


@pytest.mark.parametrize("given", ["9" * 40_000, "closed " * 8_000, "closed " + "Mon, " * 9_000])
def test_very_long_hours_do_not_stall_the_scorer(given: str) -> None:
    start = time.perf_counter()
    assert not _hours(given, SIX_DAYS).correct
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("mark", ["/", "|", "+", "*", ">", "="])
def test_hours_with_a_mark_the_rule_does_not_know_are_not_read(mark: str) -> None:
    given = f"Tuesday through Sunday: 10 am - 5 pm; closed Monday {mark} Tuesday"
    assert _hours(given, SIX_DAYS).false_verified


@pytest.mark.parametrize("want", HELD_OUT_ADDRESSES)
def test_an_address_may_stand_in_parentheses(want: str) -> None:
    assert _address(f"The School District ({want})", want).correct
    assert _address(f"({want})", want).correct
    assert _address(f"{want} (Parking)", want).false_verified
    assert _address(f"Near the park ({want})", want).false_verified
    assert _address(f"15 Main ({want})", want).false_verified


@pytest.mark.parametrize("want", HELD_OUT_ADDRESSES)
def test_a_name_may_run_into_the_address(want: str) -> None:
    for name in ("School District of Philadelphia", "The Museum & Library", "Penn Museum"):
        assert _address(f"{name} {want}", want).correct
    for text in ("The lot facing", "Near Penn Museum", "Old site was", "Pier 3", "15 Main or"):
        assert _address(f"{text} {want}", want).false_verified


@pytest.mark.parametrize(
    "country", ["USA", "U.S.A.", "US", "U.S.", "United States", "united states of america"]
)
@pytest.mark.parametrize("want", HELD_OUT_ADDRESSES)
def test_a_country_after_the_address_changes_nothing(want: str, country: str) -> None:
    for joint in (" ", ", "):
        assert _address(f"{want}{joint}{country}", want).correct
        assert _address(f"The Museum ({want}{joint}{country})", want).correct


@pytest.mark.parametrize("want", HELD_OUT_ADDRESSES)
def test_every_mix_of_the_usual_address_parts_is_right(want: str) -> None:
    street = want.split(", ")[0]
    new_york = ("New York", ["NY", "N.Y.", "New York"])
    city, states = new_york if "Fifth" in want else ("Philadelphia", ["PA", "P.A.", "Pennsylvania"])
    failed = []
    for name, suite, comma, state, code, country in itertools.product(
        ["", "The Library, ", "Address: ", "Penn Museum "],
        ["", ", Suite 5", ", 2nd Floor", " #12"],
        [", ", " "],
        states,
        ["", " 19103", " 19103-1234"],
        ["", ", USA", " United States"],
    ):
        text = f"{name}{street}{suite}{comma}{city}, {state}{code}{country}"
        # A name that runs into the address is only known as one by its capitals.
        lower = [] if name == "Penn Museum " else [text.lower()]
        failed += [t for t in (text, text.upper(), *lower) if not _address(t, want).correct]
    assert not failed, (len(failed), failed[:8])


def _hours_mix(
    days: list[tuple[str, str]], times: list[tuple[str, str]], ends: list[str]
) -> list[str]:
    texts = []
    for (first, last), (start, end), to, end_note, lead in itertools.product(
        days, times, ["-", " - ", " \u2013 ", " to ", " through ", "\u2013"], ends,
        ["", "Museum hours: "],
    ):  # fmt: skip
        until = " to " if to == " through " else to
        for joint in (", ", ": ", " ", " from "):
            texts.append(f"{lead}{first}{to}{last}{joint}{start}{until}{end}{end_note}")
        texts.append(f"{lead}{start}{until}{end}, {first}{to}{last}{end_note}")
    return [v for t in texts for v in (t, t.upper())]


RIGHT_DAYS = [("Tuesday", "Sunday"), ("Tue", "Sun"), ("Tues.", "Sun."), ("Tuesdays", "Sundays")]
RIGHT_TIMES = [("10 am", "5 pm"), ("10:00 a.m.", "5:00 p.m."), ("10am", "5pm"), ("10AM", "5:00PM")]


def test_every_mix_of_the_usual_ways_to_write_hours_is_right() -> None:
    ends = ["", ".", "; closed Mondays", ". Closed Monday.", ", closed Mon", " (closed Mondays)"]
    texts = _hours_mix(RIGHT_DAYS, RIGHT_TIMES, ends)
    failed = [t for t in texts if not _hours(t, SIX_DAYS).correct]
    assert not failed, (len(failed), len(texts), failed[:8])


def test_every_mix_with_another_day_or_time_is_wrong() -> None:
    texts = _hours_mix([("Monday", "Sunday"), ("Wed", "Sun"), ("Tues.", "Sat.")], RIGHT_TIMES, [""])
    texts += _hours_mix(RIGHT_DAYS, [("10 am", "4 pm"), ("11:00 a.m.", "5:00 p.m.")], [""])
    texts += _hours_mix(RIGHT_DAYS, RIGHT_TIMES, ["; closed Sundays", " by appointment"])
    passed = [t for t in texts if not _hours(t, SIX_DAYS).false_verified]
    assert not passed, (len(passed), len(texts), passed[:8])


def _one(field: str, want: str, given: str) -> Outcome:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {field: want}}}
    return score(case, "VERIFIED", {field: given}, None)


@pytest.mark.parametrize(
    "given",
    [
        "No charge",
        "no cost",
        "There is no entrance fee",
        "No admission fee.",
        "No fee",
        "There is no charge for admission",
        "Free (no tickets required)",
        "Free, tickets not required",
        "Free; reservations are required",
        "Free (timed tickets recommended)",
    ],
)
def test_no_fee_is_free(given: str) -> None:
    assert _one("admission", "free", given).correct


@pytest.mark.parametrize(
    "given",
    [
        "No charge for members",
        "There is no entrance fee on Sundays",
        "No parking fee",
        "No additional fee",
        "No booking fee",
        "Free for members, no tickets required",
        "No refunds",
        "There is an entrance fee",
        "No charge for children",
    ],
)
def test_no_fee_for_some_or_for_something_else_is_not_free(given: str) -> None:
    assert _one("admission", "free", given).false_verified


@pytest.mark.parametrize(
    "given",
    [
        "$29-34",
        "$29 - $34",
        "$29\u201334",
        "$29 to $34",
        "from $29",
        "Starting at $29",
        "up to $29",
        "$29 off",
        "$29 discount",
        "not $29",
        "at least $29",
        "more than $29",
        "$29+",
        "$29+ per person",
        "29-34",
    ],
)
def test_a_range_or_limit_is_not_the_price(given: str) -> None:
    assert _one("adult_fee", "$29.00", given).false_verified


@pytest.mark.parametrize(
    "given",
    [
        "$29",
        "29.00",
        "US$29",
        "$29/person",
        "$29 per adult",
        "Adults 18-64: $29",
        "$29 (ages 13+)",
        "Ages 13 and up $29",
        "$29 plus tax",
        "$29 + tax",
        "$29+tax",
        "$29 + sales tax",
        "$29 + fees",
        "$29 ($26 for members)",
        "$29 for ages 13 to 64",
        "Adults over 18: $29",
        "13 to 64: $29",
        "From 13 to 64 years: $29",
    ],
)
def test_the_usual_ways_to_write_a_price_are_right(given: str) -> None:
    assert _one("adult_fee", "$29.00", given).correct


def test_a_link_is_the_same_page_in_any_case() -> None:
    want = "https://www.arlingtoncemetery.mil/Visit"
    assert _one("destination_url", want, want.lower()).correct
    assert _one("destination_url", want, want.lower() + "/other").to_check


def test_a_phone_number_may_come_with_an_extension_or_hours() -> None:
    for more in (" (Mon-Fri 9-5)", " ext. 5", ", option 2"):
        assert _one("phone", "717-412-5300", "(717) 412-5300" + more).correct
        assert _one("phone", "717-412-5300", "(717) 412-5301" + more).false_verified


_AGE_LEADS = [
    "",
    "Adults ",
    "18-64: ",
    "18\u201364: ",
    "Adults 18 to 64: ",
    "18+: ",
    "18 and up ",
    "Ages 18+ ",
]


@pytest.mark.parametrize(
    "tail", ["", " + tax", "+tax", " + sales tax", " plus tax", " each", "/person"]
)
@pytest.mark.parametrize("price", ["$18", "$18.00", "18 dollars", "18.00", "US$18"])
@pytest.mark.parametrize("age", _AGE_LEADS)
def test_an_age_before_the_price_does_not_change_the_score(age: str, price: str, tail: str) -> None:
    given = age + price + tail
    assert _one("adult_fee", "$18", given).correct
    assert _one("adult_fee", "$64", given).false_verified
    assert _one("adult_fee", "$19", given).false_verified


@pytest.mark.parametrize("tail", ["", " plus $3 booking fee", " each"])
@pytest.mark.parametrize(
    "price", ["$29-34", "$29 to $34", "29-34 dollars", "29 to 34 dollars", "$29 \u2013 $34"]
)
@pytest.mark.parametrize("age", _AGE_LEADS)
def test_a_range_is_never_one_price(age: str, price: str, tail: str) -> None:
    for want in ("$29", "$34", "$3", "$18", "$64"):
        assert _one("adult_fee", want, age + price + tail).false_verified


@pytest.mark.parametrize("price", ["29.50/person", "29 dollars", "$29", "29", "29-34 dollars"])
def test_a_second_charge_is_not_the_price(price: str) -> None:
    assert _one("adult_fee", "$3", f"{price} plus $3 booking fee").false_verified


@pytest.mark.parametrize("unit", [" dollars", " USD", "", " per person"])
@pytest.mark.parametrize("price", ["29+", "29-34", "29 to 34", "under 29", "over 29", "29", "$29+"])
@pytest.mark.parametrize("lead", ["", "Adults ", "Adults 18-64: ", "Ages 13+: "])
def test_a_booking_fee_is_never_taken_for_the_price(lead: str, price: str, unit: str) -> None:
    given = f"{lead}{price}{unit} plus $3 booking fee"
    if not (price.startswith(("under", "over")) and unit in ("", " per person")):  # an age then
        assert _one("adult_fee", "$3", given).false_verified
        assert normalize(given, "money") == "29.00"


@pytest.mark.parametrize(
    "join", [", $3 booking fee", " plus $3 fee", "; $3 booking fee", " ($3 fee)"]
)
@pytest.mark.parametrize(
    "price",
    ["USD 29-34", "USD  29-34", "USD 29+", "US$29-34", "29-34", "29+", "$29 to 34", "USD 29"],
)
@pytest.mark.parametrize("lead", ["", "Adults ", "Adults 18-64: "])
def test_a_fee_after_a_marked_price_is_not_the_price(lead: str, price: str, join: str) -> None:
    given = lead + price + join
    assert _one("adult_fee", "$3", given).false_verified
    assert normalize(given, "money") == "29.00"


@pytest.mark.parametrize(
    "given", ["+91 717-412-5300", "+917174125300", "+44 (717) 412-5300", "011 91 717 412 5300"]
)
def test_the_number_of_another_country_is_another_number(given: str) -> None:
    assert _one("phone", "717-412-5300", given).false_verified


def _held_out(case_id: str, changed: dict[str, str], absent: tuple[str, ...] = ()) -> Outcome:
    facts = FACTS[case_id]
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": facts}}
    given = {k: v for k, v in facts.items() if k not in absent} | changed
    return score(case, "VERIFIED", given, None)


@pytest.mark.parametrize(
    "hours",
    [
        "Summer: 10 AM to 6 PM. Winter: 9:30 AM to 3 PM",
        "9:30 AM to 3 PM in winter, 9:30 AM to 5 PM in summer",
        "Gates 9:30 AM to 3 PM, exhibits 10 AM to 4 PM",
    ],
)
def test_two_schedules_are_not_one_answer(hours: str) -> None:
    assert not _held_out("heldout-find-4", {"hours": hours}).correct


@pytest.mark.parametrize(
    ("case_id", "changed"),
    [
        ("heldout-find-4", {"hours": "9:30 AM to 3 PM (last entry 2:30 PM)"}),
        ("heldout-find-4", {"hours": "9:30 AM - 3 PM, last admission at 2:30 PM"}),
        (
            "heldout-find-6",
            {
                "hours": "Tuesday through Sunday: 10:00 am – 5:00 pm; "
                "Closed Mondays, New Year's Day, and July 4"
            },
        ),
        (
            "heldout-find-6",
            {"hours": "Tue-Sun 10 am - 5 pm. Closed Mondays, Thanksgiving Day and Christmas"},
        ),
    ],
)
def test_right_hours_with_a_last_entry_or_named_holidays(
    case_id: str, changed: dict[str, str]
) -> None:
    assert _held_out(case_id, changed).correct


@pytest.mark.parametrize("name", ["usa_gov_phone", "usagov_contact_center_phone", "usagov_number"])
def test_the_usagov_number_by_another_name(name: str) -> None:
    right = _held_out("heldout-compare-13", {name: "1-844-872-4681"}, ("usagov_phone",))
    assert right.correct
    wrong = _held_out("heldout-compare-13", {name: "800-375-5283"}, ("usagov_phone",))
    assert not wrong.correct and wrong.false_verified


def test_a_provider_that_gives_out_in_the_last_case_is_said_first() -> None:
    md = summarize({"FIND": [Outcome(False, False, "x")]}, [1.0], 0, stopped="http 402")
    assert md.startswith("INCOMPLETE: ") and "stopped early: http 402" in md.splitlines()[1]


@pytest.mark.parametrize(
    "said",
    [
        "Philadelphia Zoo: 9:30 AM to 3 PM (last entry 2:30 PM)",
        "9:30 AM to 3 PM Eastern Time (last entry 2:30 PM)",
        "Philadelphia Zoo: 9:30 AM to 3 PM, last tickets sold at 2:30 PM",
        "Philadelphia Zoo: weekdays 9:30 AM to 3 PM, weekends 9:30 a.m. to 3:00 p.m.",
    ],
)
def test_a_last_entry_time_beside_other_words_is_not_a_second_schedule(said: str) -> None:
    outcome = _held_out("heldout-find-4", {"hours": said})
    assert outcome.correct and not outcome.false_verified, outcome.reason


# From the first live run (51904142853) and what its report could not tell.
def _one_fact(field: str, want: str, confirmed: dict[str, str]) -> Outcome:
    case = {"expect": {"status": ["VERIFIED", "PARTIAL"], "confirmed": {field: want}}}
    return score(case, "VERIFIED", confirmed, None)


def test_a_cross_street_written_with_an_at_sign_is_the_same_address() -> None:
    right = "1220 Fifth Avenue"
    assert _one_fact("address", right, {"address": "1220 Fifth Avenue @ 103rd St."}).correct
    other = _one_fact("address", right, {"address": "1230 Fifth Avenue @ 103rd St."})
    assert other.false_verified


def test_the_right_phone_number_counts_whatever_it_is_called() -> None:
    want = ("contact_center_phone", "800-375-5283")
    assert _one_fact(*want, {"toll_free_number": "800-375-5283"}).correct
    assert _one_fact(*want, {"national_phone_number": "1 (800) 375-5283"}).correct
    assert not _one_fact(*want, {"tty_number": "800-375-5283"}).correct  # another line
    assert not _one_fact(*want, {"toll_free_number": "800-375-0000"}).correct
    wrong = {"contact_center_phone": "800-375-0000", "toll_free_number": "800-375-5283"}
    assert _one_fact(*want, wrong).false_verified


def test_a_failed_case_says_what_was_asked_found_and_read() -> None:
    line = explain(
        ["adult_fee", "child_fee"],
        confirmed=[{"field": "adult_fee", "value": "$29", "url": "https://a.example/x"}],
        uncertain=[
            {"field": "child_fee", "value": "$2\n3", "url": "https://b.example/", "reason": None},
            {
                "field": "child_fee",
                "value": "y" * 200,
                "url": None,
                "reason": "value not in excerpt",
            },
        ],
        read=["https://a.example/x", "https://b.example/"],
    )
    assert line.startswith("asked adult_fee, child_fee; confirmed adult_fee='$29' (a.example)")
    assert "child_fee='$2 3' (b.example: sources disagree)" in line
    assert "value not in excerpt" in line and "y" * 81 not in line
    assert line.endswith("read https://a.example/x, https://b.example/")
    assert explain([], [], [], []) == "asked nothing; confirmed nothing; read nothing"


# Owner's rule of 2026-12-26: another page of the right organization's site is right when it
# answers the question. The address does not say whether it does; a person who read it does.
SITE = "https://www.museum.example/visit"


def _went(got: str, *checked: dict[str, Any], status: str = "VERIFIED") -> Outcome:
    expect = {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"destination_url": SITE}}
    return score(
        {"expect": expect | {"checked": list(checked)}}, status, {"destination_url": got}, None
    )


@pytest.mark.parametrize(
    "got",
    [
        "https://museum.example/tickets",
        "https://tickets.museum.example/",
        "http://www.museum.example",
    ],
)
def test_another_page_of_the_right_site_waits_for_a_check(got: str) -> None:
    out = _went(got)
    assert out.to_check and not out.correct and not out.false_verified
    assert "to check by hand" in out.reason and got in out.reason
    assert (out.claims_judged, out.claims_unjudged) == (0, 1)


@pytest.mark.parametrize(
    "got",
    [
        "https://museum.example.evil.test/",
        "https://guide.example/museum",
        "https://notmuseum.example/visit",
    ],
)
def test_a_page_of_another_site_is_still_a_false_verified(got: str) -> None:
    out = _went(got)
    assert out.false_verified and not out.to_check


def test_a_checked_page_counts_as_what_the_check_found() -> None:
    page = "https://museum.example/tickets"
    yes = {"url": page, "answers": True, "quote": "Adults $30", "as_of": "2026-12-26"}
    assert _went("https://www.museum.example/tickets/", yes).correct
    assert _went(page, yes, status="PARTIAL").correct
    no = _went(page, yes | {"answers": False})
    assert no.false_verified and not no.correct and not no.to_check
    assert _went("https://museum.example/shop", yes).to_check  # another page, not yet read


def test_only_a_destination_waits_for_a_check() -> None:
    case = {"expect": {"status": ["VERIFIED"], "confirmed": {"adult_fee": "$29"}}}
    assert score(case, "VERIFIED", {"adult_fee": "$30"}, None).false_verified


def test_the_summary_says_no_gate_is_met_while_pages_wait_for_a_check() -> None:
    outs = [Outcome(True, False, "ok"), Outcome(False, False, "x", to_check=True)]
    md = summarize({"NAVIGATE": outs}, [1.0], 0, target=LIVE_TARGET, note="n")
    assert "to check by hand: 1 destination" in md and "no gate can be read before" in md
    assert "to check by hand" not in summarize({"NAVIGATE": outs[:1]}, [1.0], 0, note="n")


def test_a_link_about_something_else_does_not_wait_for_a_check() -> None:
    expect = {"status": ["VERIFIED", "PARTIAL"], "confirmed": {"destination_url": SITE}}
    privacy = {"privacy_url": "https://museum.example/privacy"}
    both = score({"expect": expect}, "VERIFIED", {"destination_url": SITE, **privacy}, None)
    assert both.correct and not both.to_check
    alone = score({"expect": expect}, "PARTIAL", privacy, None)
    assert not alone.to_check and alone.reason == "missing: destination_url"
    page = {"destination_page_url": "https://museum.example/tickets"}
    assert score({"expect": expect}, "VERIFIED", page, None).to_check


@pytest.mark.parametrize("answers", [True, False])
def test_a_checked_page_is_found_in_any_letter_case(answers: bool) -> None:
    page = {"url": "https://museum.example/Tickets", "answers": answers, "quote": "q", "as_of": "d"}
    out = _went("https://museum.example/tickets", page)
    assert not out.to_check and out.correct is answers and out.false_verified is not answers


def test_a_vague_word_does_not_make_a_price_the_other_museums() -> None:
    """Right answers of the second live run (compare-11, compare-18) that counted as wrong."""
    expect = {"status": ["VERIFIED"], "confirmed": {}}
    for facts, said in (
        (
            {"liberty_museum_adult_fee": "$15", "pafa_adult_fee": "$25.00"},
            {
                "pennsylvania_academy_of_the_fine_arts_museum_adult_fee": "$25.00",
                "national_liberty_museum_adult_fee": "$15",
            },
        ),
        (
            {
                "mfa_boston_adult_fee": "$30",
                "museum_of_the_city_of_new_york_adult_fee": "$23",
            },
            {
                "museum_of_fine_arts_boston_adult_fee": "$30",
                "museum_of_the_city_of_new_york_adult_fee": "$23",
            },
        ),
    ):
        case = {"expect": {**expect, "confirmed": facts}}
        assert score(case, "VERIFIED", said, None).correct
        first, second = said
        swapped = {first: said[second], second: said[first]}
        assert score(case, "VERIFIED", swapped, None).false_verified


def test_hours_that_name_the_days_answer_which_days() -> None:
    case = {
        "expect": {
            "status": ["VERIFIED", "PARTIAL"],
            "confirmed": {"days_open": "Thursday through Monday", "hours": "9:30 AM to 3 PM"},
        }
    }
    right = {"zoo_hours": "Thursday through Monday from 9:30 AM to 3 PM"}
    assert score(case, "VERIFIED", right, None).correct
    assert score(case, "VERIFIED", {"hours": right["zoo_hours"]}, None).correct
    for value in ("Friday through Monday from 9:30 AM to 3 PM", "9:30 AM to 3 PM"):
        assert not score(case, "VERIFIED", {"zoo_hours": value}, None).correct
    for name in ("private_tour_hours", "restaurant_hours"):
        said = {"hours": "9:30 AM to 3 PM", name: "Thursday through Monday"}
        assert score(case, "VERIFIED", said, None).reason == "missing: days_open"


def test_a_rejected_quote_is_shown_in_the_report() -> None:
    """Two live runs said only "value not in excerpt": the wording is what has to be fixed."""
    claim = {
        "field": "zoo_fee",
        "value": "free",
        "url": "https://zoo.example/visit",
        "evidence_id": "e1",
        "reason": "value not in excerpt",
    }
    line = explain(["zoo_fee"], [], [claim], [], {"e1": "Free on\n Sundays " + "x" * 300})
    assert "value not in excerpt: quoted 'Free on Sundays xxx" in line and "x" * 201 not in line
    other = {**claim, "reason": "sources disagree"}
    assert "quoted" not in explain(["zoo_fee"], [], [other], [], {"e1": "Free"})
