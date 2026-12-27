import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import pytest

from relay_worker.providers.model import Intent
from relay_worker.verification.free import quoted_free
from relay_worker.verification.verifier import (
    Claim,
    EvidenceRecord,
    Receipt,
    VerifiedClaim,
    _amounts_in,
    _dates_in,
    build_receipt,
    classify_source,
    kind_for,
    normalize,
    same_fact_key,
    value_kind,
    verify_claims,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
DOC = (
    "Summer Soccer Skills Camp. A six-week introduction for children ages 7–9. "
    "Registration opens March 1, 2026 and closes April 15, 2026. "
    "Location: Fairmount Park, Field 3."
)
DOC_SHA = "a" * 64
INTENT = Intent(
    task_type="FIND",
    success_predicate=["program_name", "age_range", "registration_period", "location", "fee"],
    allowed_origins=["https://www.fairmountparks.example/programs"],
)


def evidence(
    excerpt: str,
    *,
    url: str = "https://www.phila.gov/programs/soccer",
    age_h: int = 1,
    sha: str = DOC_SHA,
) -> EvidenceRecord:
    return EvidenceRecord(
        id=uuid.uuid4(),
        url=url,
        retrieved_at=NOW - timedelta(hours=age_h),
        excerpt=excerpt,
        doc_sha256=sha,
        source_quality="OFFICIAL",
    )


def claim(field: str, value: str, ev: EvidenceRecord) -> Claim:
    return Claim(field=field, value=value, evidence_id=ev.id)


def verify(
    claims: list[Claim], *evs: EvidenceRecord, docs: dict[str, str] | None = None
) -> list[VerifiedClaim]:
    return verify_claims(
        claims, {e.id: e for e in evs}, docs if docs is not None else {DOC_SHA: DOC}, now=NOW
    )


def test_supported_when_value_in_excerpt_and_excerpt_in_doc() -> None:
    ev = evidence("children ages 7–9")
    [v] = verify([claim("age_range", "ages 7–9", ev)], ev)
    assert v.supported and v.reason == "supported by source text"


def test_unsupported_when_excerpt_not_in_doc() -> None:
    ev = evidence("children ages 5–6")  # tampered: not in the fetched document
    [v] = verify([claim("age_range", "ages 5–6", ev)], ev)
    assert not v.supported and v.reason == "excerpt not found in document"


def test_unsupported_when_value_not_in_excerpt() -> None:
    ev = evidence("Registration opens March 1, 2026")
    [v] = verify([claim("fee", "$40", ev)], ev)
    assert not v.supported and v.reason == "value not in excerpt"


def test_unsupported_when_evidence_missing() -> None:
    ev = evidence("children ages 7–9")
    [v] = verify([claim("age_range", "ages 7–9", ev)])
    assert not v.supported and v.reason == "evidence not found"


def test_stale_evidence_is_unsupported() -> None:
    ev = evidence("children ages 7–9", age_h=25)
    [v] = verify([claim("age_range", "ages 7–9", ev)], ev)
    assert not v.supported and v.reason == "evidence older than 24h"


@pytest.mark.parametrize(
    ("value", "kind", "expected"),
    [
        ("March 1, 2026", "date", "2026-03-01"),
        ("2026-03-01", "date", "2026-03-01"),
        ("03/01/2026", "date", "2026-03-01"),
        ("Mar 1 2026", "date", "2026-03-01"),
        # Day-first spelled dates (a documented lost-answer cause; UK-style pages and
        # plenty of US institutions write them): 15 March 2027, 3 Sept 2026.
        ("15 March 2027", "date", "2027-03-15"),
        ("15 Mar 2027", "date", "2027-03-15"),
        ("3 Sept 2026", "date", "2026-09-03"),
        ("$40.00", "money", "40.00"),
        ("40 dollars", "money", "40.00"),
        ("USD 1,250", "money", "1250.00"),
        ("  Ages  7–9 ", "text", "ages 7-9"),
        ("Fairmount Park,\nField 3", "text", "fairmount park, field 3"),
    ],
)
def test_normalize(value: str, kind: str, expected: str) -> None:
    assert normalize(value, kind) == expected  # type: ignore[arg-type]


def test_date_normalization_matches_variants() -> None:
    ev = evidence("Registration opens March 1, 2026")
    [v] = verify([claim("registration_period", "2026-03-01", ev)], ev)
    assert v.supported


def test_date_range_supported_when_both_dates_in_excerpt() -> None:
    ev = evidence("Registration opens March 1, 2026 and closes April 15, 2026.")
    [ok] = verify([claim("registration_period", "March 1, 2026 – April 15, 2026", ev)], ev)
    [bad] = verify([claim("registration_period", "March 1, 2026 – April 30, 2026", ev)], ev)
    assert ok.supported and not bad.supported


def test_missing_fee_yields_partial_with_not_published() -> None:
    ev = evidence("Summer Soccer Skills Camp")
    verified = verify(
        [
            claim("program_name", "Summer Soccer Skills Camp", ev),
            claim("age_range", "ages 7–9", evidence("children ages 7–9")),
        ],
        ev,
    )
    # second claim has no evidence in the map -> unsupported; fee has no claim at all
    receipt = build_receipt(INTENT, verified, None)
    assert receipt.status == "PARTIAL"
    assert [c.field for c in receipt.confirmed] == ["program_name"]
    assert [c.field for c in receipt.uncertain] == ["age_range"]
    assert receipt.missing == [
        {"field": "registration_period", "value": "Not published"},
        {"field": "location", "value": "Not published"},
        {"field": "fee", "value": "Not published"},
    ]


def test_kind_inferred_from_field_name() -> None:
    ev = evidence("Fee: $40 per child")
    assert claim("registration_period", "x", ev).kind == "date"
    assert claim("fee", "$40", ev).kind == "money"
    assert claim("location", "x", ev).kind == "text"
    [v] = verify([claim("fee", "40.00", ev)], ev, docs={DOC_SHA: "Fee: $40 per child"})
    assert v.supported


def test_all_predicate_fields_supported_yields_verified() -> None:
    intent = INTENT.model_copy(update={"success_predicate": ["program_name", "age_range"]})
    e1, e2 = evidence("Summer Soccer Skills Camp"), evidence("children ages 7–9")
    verified = verify(
        [
            claim("program_name", "Summer Soccer Skills Camp", e1),
            claim("age_range", "ages 7–9", e2),
        ],
        e1,
        e2,
    )
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "VERIFIED"
    assert receipt.uncertain == [] and receipt.missing == []
    assert receipt.next_action == {"label": "Open official page", "url": e1.url}


def test_conflicting_dates_two_sources_yields_partial_with_both_claims_uncertain() -> None:
    other_doc = "Registration opens March 8, 2026 for all camps."
    e1 = evidence("Registration opens March 1, 2026")
    e2 = evidence(
        "Registration opens March 8, 2026", url="https://camps.example/list", sha="b" * 64
    )
    intent = INTENT.model_copy(update={"success_predicate": ["registration_period"]})
    verified = verify(
        [
            claim("registration_period", "March 1, 2026", e1),
            claim("registration_period", "March 8, 2026", e2),
        ],
        e1,
        e2,
        docs={DOC_SHA: DOC, "b" * 64: other_doc},
    )
    assert all(v.supported for v in verified)
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "PARTIAL"
    assert receipt.confirmed == []
    assert {c.value for c in receipt.uncertain} == {"March 1, 2026", "March 8, 2026"}


def test_unsupported_claim_for_predicate_field_blocks_verified() -> None:
    e1, e2 = evidence("Summer Soccer Skills Camp"), evidence("children ages 7–9")
    intent = INTENT.model_copy(update={"success_predicate": ["program_name"]})
    verified = verify(
        [
            claim("program_name", "Summer Soccer Skills Camp", e1),
            claim("program_name", "Winter Camp", e2),
        ],
        e1,
        e2,
    )
    assert build_receipt(intent, verified, None).status == "PARTIAL"


def test_blocked_code_yields_blocked() -> None:
    receipt = build_receipt(INTENT, [], "POLICY_PRIVATE_ADDRESS")
    assert receipt.status == "BLOCKED"
    assert receipt.blocked_code == "POLICY_PRIVATE_ADDRESS"
    assert receipt.next_action is None
    assert len(receipt.missing) == len(INTENT.success_predicate)


def test_non_official_source_cta_label() -> None:
    ev = evidence("Summer Soccer Skills Camp", url="https://camps.example/list")
    ev = ev.model_copy(update={"source_quality": "THIRD_PARTY"})
    intent = INTENT.model_copy(update={"success_predicate": ["program_name"]})
    receipt = build_receipt(
        intent, verify([claim("program_name", "Summer Soccer Skills Camp", ev)], ev), None
    )
    assert receipt.next_action == {"label": "Open source page", "url": ev.url}


def test_receipt_claims_carry_source_url_for_links() -> None:
    ev = evidence("Summer Soccer Skills Camp")
    receipt = build_receipt(
        INTENT, verify([claim("program_name", "Summer Soccer Skills Camp", ev)], ev), None
    )
    assert receipt.confirmed[0].url == ev.url
    assert receipt.confirmed[0].retrieved_at == ev.retrieved_at
    orphan = Claim(field="fee", value="$40", evidence_id=uuid.uuid4())
    receipt = build_receipt(INTENT, verify([orphan]), None)
    assert receipt.uncertain[0].url is None


def test_receipt_never_says_registered() -> None:
    ev = evidence("Summer Soccer Skills Camp")
    receipt = build_receipt(
        INTENT, verify([claim("program_name", "Summer Soccer Skills Camp", ev)], ev), None
    )
    assert "registered" not in receipt.model_dump_json().lower()


def test_classify_source_gov_official() -> None:
    assert classify_source("https://www.phila.gov/parks/soccer", INTENT) == "OFFICIAL"
    assert classify_source("https://parks.pa.us/x", INTENT) == "OFFICIAL"


def test_classify_source_task_url_host_organization() -> None:
    assert (
        classify_source("https://www.fairmountparks.example/programs/soccer", INTENT)
        == "ORGANIZATION"
    )


def test_classify_source_aggregator_third_party() -> None:
    assert classify_source("https://activityhero.example/listing/123", INTENT) == "THIRD_PARTY"
    assert classify_source("https://notphila.gov.evil.example/", INTENT) == "THIRD_PARTY"


def test_excerpt_limited_to_500_chars() -> None:
    with pytest.raises(ValueError, match="500"):
        evidence("x" * 501)


def test_classify_source_dot_us_is_not_official() -> None:
    assert classify_source("https://summersoccer.us/camp", INTENT) != "OFFICIAL"


# url and phone kinds (Plan 2 Task 11)


def test_kind_for_url_and_phone_fields() -> None:
    assert kind_for("destination_url") == "url"
    assert kind_for("registration_link") == "url"
    assert kind_for("contact_phone") == "phone"
    assert kind_for("fee") == "money"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("HTTPS://Example.ORG/a/#x", "https://example.org/a"),
        ("https://example.org/a", "https://example.org/a"),
        ("https://example.org/", "https://example.org"),
        ("https://example.org/A/B?x=1", "https://example.org/A/B?x=1"),
    ],
)
def test_normalize_url(value: str, expected: str) -> None:
    assert normalize(value, "url") == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("(215) 555-0100", "2155550100"),
        ("1-215-555-0100", "2155550100"),
        ("215.555.0100", "2155550100"),
    ],
)
def test_normalize_phone(value: str, expected: str) -> None:
    assert normalize(value, "phone") == expected


def test_phone_claim_matches_formatting_variants() -> None:
    doc = "Call 215.555.0100 on weekdays."
    ev = evidence("Call 215.555.0100 on weekdays.")
    [v] = verify([claim("contact_phone", "(215) 555-0100", ev)], ev, docs={DOC_SHA: doc})
    assert v.supported


def test_url_claim_supported_when_excerpt_is_the_link() -> None:
    link = "https://fixture.example/register"
    ev = evidence(link)
    doc = "Register here\n" + link + "\nhttp://10.0.0.5/admin"
    [v] = verify(
        [claim("destination_url", "HTTPS://fixture.example/register/", ev)], ev, docs={DOC_SHA: doc}
    )
    assert v.supported
    [v] = verify([claim("destination_url", "https://other.example/", ev)], ev, docs={DOC_SHA: doc})
    assert not v.supported and v.reason == "value not in excerpt"


def test_denied_destination_is_unsupported_with_its_reason() -> None:
    link = "http://10.0.0.5/admin"
    ev = evidence(link)
    [v] = verify_claims(
        [claim("destination_url", link, ev)],
        {ev.id: ev},
        {DOC_SHA: link},
        now=NOW,
        denied_urls=frozenset({normalize(link, "url")}),
    )
    assert not v.supported and v.reason == "destination not public"


def test_navigate_receipt_points_at_the_destination() -> None:
    intent = Intent(task_type="NAVIGATE", success_predicate=["destination_url"], allowed_origins=[])
    link = "https://fixture.example/register"
    ev = evidence(link, url="https://fixture.example/")
    verified = verify([claim("destination_url", link, ev)], ev, docs={DOC_SHA: link})
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "VERIFIED"
    assert receipt.next_action == {"label": "Open destination", "url": link}


def test_find_receipt_keeps_the_source_page_label() -> None:
    link = "https://fixture.example/register"
    ev = evidence(link)
    verified = verify([claim("registration_link", link, ev)], ev, docs={DOC_SHA: link})
    receipt = build_receipt(
        INTENT.model_copy(update={"success_predicate": ["registration_link"]}), verified, None
    )
    assert receipt.next_action == {"label": "Open official page", "url": ev.url}


def test_normalize_url_handles_malformed_url() -> None:
    # urlsplit raises ValueError on things like http://[::1 — normalize must not crash.
    result = normalize("http://[::1", "url")
    assert isinstance(result, str)


def test_malformed_destination_does_not_abort_verification() -> None:
    # A draft with an unparseable URL must produce an unsupported claim,
    # not a ValueError that crashes the whole verification pass.
    link = "https://fixture.example/"
    ev = evidence(link)
    bad_url = "http://[::1"
    claims = [
        claim("destination_url", bad_url, ev),
        claim("program_name", "Summer Camp", ev),
    ]
    verified = verify_claims(claims, {ev.id: ev}, {DOC_SHA: link}, now=NOW)
    assert len(verified) == 2
    # The bad URL claim is unsupported (value not in excerpt).
    url_claim = next(v for v in verified if v.claim.field == "destination_url")
    assert not url_claim.supported


# Plan 3 Task 9: deferred minors from Plan 2


def test_phone_claim_needs_a_phone_shaped_token_in_the_excerpt() -> None:
    doc = "Rooms 215 and 5550100 are open"
    ev = evidence(doc)
    [v] = verify([claim("contact_phone", "(215) 555-0100", ev)], ev, docs={DOC_SHA: doc})
    assert not v.supported and v.reason == "value not in excerpt"
    doc = "Call (215) 555-0100 today"
    ev = evidence(doc)
    [v] = verify([claim("contact_phone", "(215) 555-0100", ev)], ev, docs={DOC_SHA: doc})
    assert v.supported


def test_phone_claim_matches_the_whole_country_prefixed_number() -> None:
    doc = "Call 12155550100 today"
    ev = evidence(doc)
    [v] = verify([claim("contact_phone", "(215) 555-0100", ev)], ev, docs={DOC_SHA: doc})
    assert v.supported
    [v] = verify([claim("contact_phone", "(121) 555-5010", ev)], ev, docs={DOC_SHA: doc})
    assert not v.supported


def test_url_claim_keeps_a_closing_paren_that_belongs_to_the_link() -> None:
    link = "https://example.org/programs/Soccer_(ages_7-9)"
    ev = evidence(link)
    [v] = verify([claim("destination_url", link, ev)], ev, docs={DOC_SHA: link})
    assert v.supported
    [v] = verify([claim("destination_url", link[:-1], ev)], ev, docs={DOC_SHA: link})
    assert not v.supported
    doc = "(see https://fixture.example/register)."
    ev = evidence(doc)
    [v] = verify(
        [claim("destination_url", "https://fixture.example/register", ev)], ev, docs={DOC_SHA: doc}
    )
    assert v.supported


def test_url_claim_ignores_trailing_punctuation_in_the_excerpt() -> None:
    doc = "Register at https://fixture.example/register."
    ev = evidence(doc)
    [v] = verify(
        [claim("destination_url", "https://fixture.example/register", ev)], ev, docs={DOC_SHA: doc}
    )
    assert v.supported


def test_receipt_uncertain_claim_carries_its_reason_and_confirmed_has_none() -> None:
    intent = Intent(task_type="NAVIGATE", success_predicate=["destination_url"], allowed_origins=[])
    link = "http://10.0.0.5/admin"
    ev = evidence(link)
    verified = verify_claims(
        [claim("destination_url", link, ev)],
        {ev.id: ev},
        {DOC_SHA: link},
        now=NOW,
        denied_urls=frozenset({normalize(link, "url")}),
    )
    receipt = build_receipt(intent, verified, None)
    assert receipt.uncertain[0].reason == "destination not public"
    supported = verify([claim("destination_url", link, ev)], ev, docs={DOC_SHA: link})
    ok = build_receipt(intent, supported, None)
    assert ok.confirmed[0].reason is None


def _free(field: str, excerpt: str, value: str = "free") -> bool:
    ev = evidence(excerpt)
    [v] = verify([claim(field, value, ev)], ev, docs={DOC_SHA: excerpt})
    return v.supported


@pytest.mark.parametrize("value", ["free", "Free admission", "free of charge", "$0", "$0.00"])
@pytest.mark.parametrize(
    "excerpt",
    [
        "Admission: Free",
        "Admission is free.",
        "Tickets are free",
        "Free admission for all visitors",
        "General admission is always free, parking is $15",
        "Reservations are not required. Free entry daily.",
        "Tickets are not needed, admission is free",
        "General Admission\nFree\nHours 9 to 5",
        "| Admission | Free |",
        "The museum is free to visit",
        "Admission is free. Free parking.",
        "Admission is free to the public",
        "Admission is free every day",
        "Admission is free for everyone",
    ],
)
def test_free_confirms_a_price_when_the_text_ties_it_to_that_fee(value: str, excerpt: str) -> None:
    assert _free("admission_fee", excerpt, value)


@pytest.mark.parametrize(
    "field", ["admission_fee", "ticket_price", "adult_fee", "fee", "admission"]
)
@pytest.mark.parametrize(
    "excerpt",
    [
        "Free shipping",
        "Tickets ship with free shipping",
        "Free trial",
        "Start your free trial with any ticket",
        "Free cancellation",
        "Tickets: free cancellation up to 24 hours before",
        "Tickets are free to cancel",
        "Free parking",
        "Parking is free",
        "Admission $10, parking free",
        "Admission: free parking available",
        "Admission includes free parking",
        "Free wifi",
        "Free Wi-Fi with admission",
        "Admission includes free WiFi",
        "Ticket holders park free",
        "The admission desk has free maps",
        "Buy tickets\nThe garden is free",
        "Tickets are required and the garden is free",
        "Free",
        "Feel free to ask about admission",
        "Call our toll-free number for tickets",
    ],
)
def test_something_else_being_free_never_confirms_a_price(field: str, excerpt: str) -> None:
    assert not _free(field, excerpt)


@pytest.mark.parametrize(
    "excerpt",
    [
        "Admission is not free.",
        "Admission is no longer free",
        "Admission isn't free",
        "Admission isn\u2019t free",
        "Tickets are never free",
    ],
)
def test_a_negated_free_never_confirms_a_price(excerpt: str) -> None:
    assert not _free("admission_fee", excerpt)


@pytest.mark.parametrize(
    "excerpt",
    [
        "Admission is free for members",
        "Free admission for children under 5",
        "Adults $30, children under 5 free",
        "Admission is free on Sundays",
        "Free admission with a city pass",
        "Admission is free the first Friday of the month",
        "Admission is free for all visitors on Sundays",
        "Admission is free to visit with a paid pass",
        "Admission is free for everyone with a paid pass",
        "Admission is free every day except Monday",
        "Admission is free to all on weekends",
    ],
)
def test_free_for_some_or_sometimes_does_not_make_the_general_price_free(excerpt: str) -> None:
    assert not _free("admission_fee", excerpt)
    assert not _free("adult_fee", excerpt)


@pytest.mark.parametrize(
    ("field", "excerpt", "expected"),
    [
        ("children_admission_fee", "Adults $30, children free", True),
        ("children_admission_fee", "Adults $30, children under 5 free", False),
        ("child_fee", "Free admission for children", True),
        # An older child pays, so this is not "the child fee is free".
        ("child_fee", "Free admission for children under 5", False),
        ("child_under_5_fee", "Free admission for children under 5", True),
        ("child_fee", "Kids\nFree", True),
        ("senior_fee", "Adults $30, children under 5 free", False),
        ("adult_fee", "Adults $30 children free", False),
        ("certificate_fee", "Admission is free", False),
        ("certificate_fee", "Certificate is free", True),
        ("ferry_adult_fee", "Admission is free", False),
        ("getty_center_admission_fee", "Admission is free", False),
        ("getty_center_admission_fee", "Admission to the Getty Center is free", True),
        # Never, even for a field about it: the owner's rule names these outright.
        ("parking_fee", "Free parking", False),
        ("shipping_cost", "Free shipping", False),
    ],
)
def test_free_must_belong_to_the_fee_the_field_names(
    field: str, excerpt: str, expected: bool
) -> None:
    assert _free(field, excerpt) is expected


@pytest.mark.parametrize("value", ["not free", "free parking", "donation", ""])
def test_only_a_value_that_means_free_is_confirmed_by_it(value: str) -> None:
    assert not _free("admission_fee", "Admission is free. Free parking.", value)


def test_free_on_one_page_and_a_price_on_another_is_a_conflict() -> None:
    intent = INTENT.model_copy(update={"success_predicate": ["admission_fee"]})
    other = "e" * 64
    a, b = evidence("Admission is free"), evidence("Admission $10", sha=other)
    claims = [claim("admission_fee", "Free admission", a), claim("admission_fee", "$10", b)]
    docs = {DOC_SHA: "Admission is free", other: "Admission $10"}
    verified = verify_claims(claims, {a.id: a, b.id: b}, docs, now=NOW)
    receipt = build_receipt(intent, verified, None)
    assert all(v.supported for v in verified)
    assert receipt.status == "PARTIAL" and not receipt.confirmed


def test_two_ways_to_say_free_agree() -> None:
    intent = INTENT.model_copy(update={"success_predicate": ["admission_fee"]})
    a, b = evidence("Admission is free"), evidence("Free admission")
    claims = [claim("admission_fee", "Free", a), claim("admission_fee", "Free admission", b)]
    docs = {DOC_SHA: "Admission is free\nFree admission"}
    receipt = build_receipt(intent, verify_claims(claims, {a.id: a, b.id: b}, docs, now=NOW), None)
    assert receipt.status == "VERIFIED"


@pytest.mark.parametrize(
    ("line", "quote", "expected"),
    [
        ("Admission is free for members", "Admission is free", False),
        ("Free admission on Sundays", "Free admission", False),
        ("Admission is free, except on weekends", "Admission is free", False),
        ("Admission is free, for members only", "Admission is free", False),
        ("Admission is free (members only)", "Admission is free", False),
        ("Admission is free, donations welcome", "Admission is free", True),
        ("It is a myth that tickets are free to cancel", "tickets are free", False),
        ("Admission is free for all visitors", "Admission is free", True),
        ("Welcome! Admission is free. Parking is $15.", "Admission is free", True),
        ("Parking is free. Admission is free.", "Parking is free", False),
        ("Admission is free\nfor members only", "Admission is free", False),
        ("Free admission\non Sundays", "Free admission", False),
        ("Admission is free\nwith a city pass", "Admission is free", False),
        ("Admission is free\n(members only)", "Admission is free", False),
        ("Admission is free\nfor all visitors\non Sundays", "Admission is free", False),
        ("Admission is free\nfor everyone", "Admission is free", True),
    ],
)
def test_a_quote_cannot_leave_out_the_words_that_limit_it(
    line: str, quote: str, expected: bool
) -> None:
    ev = evidence(quote)
    doc = f"Visit us\n{line}\nHours 9 to 5"
    [v] = verify([claim("admission_fee", "free", ev)], ev, docs={DOC_SHA: doc})
    assert v.supported is expected


HOURS = "https://www.example.org/visit/hours"


def _destinations(first: str, second: str) -> str:
    intent = INTENT.model_copy(
        update={"task_type": "NAVIGATE", "success_predicate": ["destination_url"]}
    )
    a, b = evidence(f"Page address: {first}"), evidence(f"Hours: {second}")
    claims = [claim("destination_url", first, a), claim("destination_url", second, b)]
    docs = {DOC_SHA: f"{a.excerpt}\n{b.excerpt}"}
    verified = verify_claims(claims, {a.id: a, b.id: b}, docs, now=NOW)
    assert all(v.supported for v in verified)
    return build_receipt(intent, verified, None).status


@pytest.mark.parametrize(
    "other",
    [
        "http://www.example.org/visit/hours",
        "https://example.org/visit/hours",
        "https://www.example.org/visit/hours/",
        "https://www.example.org/visit/hours?utm_source=news&utm_medium=email",
        "https://www.example.org/visit/hours?gclid=abc",
    ],
)
def test_one_page_under_two_addresses_is_not_a_conflict(other: str) -> None:
    assert _destinations(HOURS, other) == "VERIFIED"


@pytest.mark.parametrize(
    "other",
    [
        "https://www.example.org/visit",
        "https://www.example.org/visit/hours?id=2",
        "https://shop.example.org/visit/hours",
        "https://www.example.com/visit/hours",
        "https://www.example.org:8443/visit/hours",
        "https://www.example.org/visit/Hours",
        "https://www.example.org.evil.test/visit/hours",
    ],
)
def test_two_different_pages_are_still_a_conflict(other: str) -> None:
    assert _destinations(HOURS, other) == "PARTIAL"


def test_a_claimed_address_must_still_be_written_as_the_page_has_it() -> None:
    ev = evidence(f"Page address: {HOURS}")
    [v] = verify(
        [claim("destination_url", "https://example.org/visit/hours", ev)],
        ev,
        docs={DOC_SHA: ev.excerpt},
    )
    assert not v.supported


@pytest.mark.parametrize(
    "excerpt",
    [
        # Codex review of PR 28: a known audience or verb hid the rest of the sentence.
        "Admission is free for all visitors on Sundays",
        "Admission is free to visit with a paid pass",
        "Admission is free\nfor members only",
        "Free admission\non Sundays",
        # The restriction comes first, or in its own clause or sentence.
        "On Sundays, admission is free",
        "With a city pass, admission is free",
        "If you have a library card, admission is free",
        "First Fridays: free admission",
        "Members\nFree admission",
        "On Sundays\nAdmission is free",
        "Admission is free. Members only.",
        "Admission is free, weekends excluded",
        "Admission is free*",
        # Not a statement that it is free.
        "Is admission free?",
        "There is no free admission",
        "Win free admission",
        "Buy a pass and get free admission",
        "Admission was free until 2020",
        "Admission is almost free",
        "It is a myth that admission is free",
        "Free Admission Day",
        # Something else, or a price next to it.
        "Admission to the gift shop is free",
        "Admission is free but tickets cost $5",
        "| Admission | Free | $10 |",
        "Admission is free and special exhibitions are extra",
        "Admission is free every first Friday",
    ],
)
def test_every_word_of_the_statement_must_be_unconditional(excerpt: str) -> None:
    assert not _free("admission_fee", excerpt)


@pytest.mark.parametrize("quote", ["Admission is free", "Free admission"])
@pytest.mark.parametrize(
    "rest", ["\nfor members only", "\nOn Sundays", "\n(with a city pass)", "\nMembers only", "*"]
)
def test_a_quote_cannot_leave_out_a_limit_on_the_next_line(quote: str, rest: str) -> None:
    ev = evidence(quote)
    [v] = verify([claim("admission_fee", "free", ev)], ev, docs={DOC_SHA: f"Visit\n{quote}{rest}"})
    assert not v.supported


@pytest.mark.parametrize(
    ("field", "excerpt", "expected"),
    [
        ("special_exhibition_admission_fee", "Admission is free", False),
        ("tour_ticket_price", "Tickets are free", False),
        ("tour_ticket_price", "Tour tickets are free", True),
        ("child_fee", "Children 5-12 $15, children under 5 free", False),
        ("children_under_5_fee", "Children 5-12 $15, children under 5 free", True),
        ("child_fee", "Admission: Adults $20, Children free", True),
        ("child_fee", "Admission is free for children on Sundays", False),
        ("admission_fee", "Enjoy free admission every day", True),
        ("admission_fee", "Admission is free and open to the public", True),
        ("admission_fee", "Admission to the museum is always free", True),
        ("admission_fee", "Admission is free for everyone, donations welcome", True),
    ],
)
def test_the_fee_and_the_people_must_be_the_ones_the_field_names(
    field: str, excerpt: str, expected: bool
) -> None:
    assert _free(field, excerpt) is expected


def test_a_stray_zero_does_not_confirm_free() -> None:
    assert not _free("admission_fee", "Admission $10. Parking lot 0 miles away")
    assert not _free("admission_fee", "Admission $10. Parking lot 0 miles away", "$0")
    assert _free("admission_fee", "Admission: $0", "$0")


REVIEWED = {  # independent review, 2026-12-25: each of these was confirmed as free
    "admission_fee": """
        Closed 12:00 to 1:00. Admission $25
        Admission is $20 plus $0 booking fee
        No free admission
        Is admission free? No, it costs $25.
        None of our tickets are free
        Not all of our tickets are free
        We do not currently offer any form of free admission
        If you are a member, admission is free
        Free admission to the museum on Sundays
        Free admission to the museum with a library pass
        Admission is free to the public on Sundays
        Admission is free for everyone on Sundays
        Admission is free daily after 5 pm
        Admission is free every day after 4pm
        Admission is free for guests of the hotel
        Free admission for all EBT recipients
        Admission is free and $20 for non-residents
        Admission is free, members only
        Admission is free, Sundays only
        Admission is free; members only
        Admission is free, provided you are a resident
        Admission is free, unless there is an exhibition
        Admission is free, though a donation of $20 is required
        Companion ticket is free
        Garden admission is free
        Admission for SNAP recipients is free
        Step free entrance
        Barrier free entrance.
        Smoke free entrance
        Enter to win free tickets
        Enter for free tickets
        Membership includes free admission
        $25 general admission / Free daily tours
        Tickets / Free and discounted programs
        https://x.org/tickets/free
        https://x.org/search?q=free+admission
        Page address: https://x.org/events?type=ticket&price=free
        Admission is free. Non-residents pay $25.
        Free admission offer
        $0 for members, $25 for others
    """,
    "adult_fee": """
        Adults $30. Open 10:00 am
        Admission is free for adults over 65
    """,
    "parking_fee": "Free parking 8:00 to 5:00",
    "special_exhibition_ticket_price": """
        General admission is free, special exhibition tickets are $18
    """,
    "imax_ticket_price": "Museum admission is free",
    "birth_certificate_fee": "Death certificate is free",
    "class_fee": "Your first class is free",
    "child_fee": "Children 3-12 $23, under 3 free",
}


@pytest.mark.parametrize(
    ("field", "excerpt"),
    [
        (field, line.strip().replace(" / ", "\n"))
        for field, lines in REVIEWED.items()
        for line in lines.strip().splitlines()
    ],
)
def test_the_reviewed_phrasings_never_confirm_free(field: str, excerpt: str) -> None:
    assert not _free(field, excerpt)
    assert not _free(field, excerpt, "$0")


@pytest.mark.parametrize(
    ("quote", "page"),
    [
        ("| Admission | Free |", "| | Members | Non-members |\n| Admission | Free | $25 |"),
        ("| Admission | Free |", "| | Members |\n| Admission | Free |"),
        ("Admission is free", "Admission is free\nfor members only. Everyone else pays $25."),
        ("Admission: Free", "Members\nAdmission: Free\nNon-members\nAdmission: $25"),
        ("Free admission", "Win\nFree admission* with entry"),
    ],
)
def test_the_page_around_the_quote_can_withdraw_it(quote: str, page: str) -> None:
    ev = evidence(quote)
    [v] = verify([claim("admission_fee", "free", ev)], ev, docs={DOC_SHA: page})
    assert not v.supported


@pytest.mark.parametrize(
    ("value", "page", "expected"),
    [
        ("Admission is free", "Admission is free for members", False),
        ("Free parking", "Free parking. Admission $25", False),
        ("Free.", "Admission is $25. Parking is Free.", False),
        ("Admission is free", "Admission is free for all visitors", True),
        ("free for members", "Admission is free for members", True),  # says its own limit
        ("Timed tickets required", "Timed tickets required", True),
    ],
)
def test_an_admission_text_claim_follows_the_same_rule(
    value: str, page: str, expected: bool
) -> None:
    assert _free("admission", page, value) is expected


@pytest.mark.parametrize(
    ("excerpt", "expected"),
    [
        ("General admission is free. Tickets for special exhibitions are $18.", True),
        ("Admission is free. Guided tours are $10.", True),
        ("Admission is free. Tickets are $18.", False),
        ("Admission is free. Non-residents $18, tours included.", False),
        ("Special exhibitions are $18. Tours are free.", False),
    ],
)
def test_a_price_for_a_separate_product_does_not_contradict_free(
    excerpt: str, expected: bool
) -> None:
    assert _free("admission_fee", excerpt) is expected


@pytest.mark.parametrize(
    ("field", "url", "excerpt", "expected"),
    [
        ("walters_admission", "https://thewalters.org/visit/", "Admission is free", True),
        ("walters_admission_fee", "https://thewalters.org/visit/", "Admission is free", True),
        ("walters_admission", "https://artbma.org/visit", "Admission is free", False),
        ("getty_center_admission", "https://www.getty.edu/visit/", "Admission is free", True),
        ("getty_villa_admission", "https://www.getty.edu/visit/", "Admission is free", False),
        ("national_archives_museum_admission", "https://museum.archives.gov/", "Free entry", True),
        ("national_gallery_admission", "https://museum.archives.gov/", "Free entry", False),
        ("walters_tour_price", "https://thewalters.org/", "Admission is free", False),
        ("walters_exhibition_admission", "https://thewalters.org/", "Admission is free", False),
        ("tour_admission_fee", "https://citytours.org/", "Admission is free", False),
        (
            "admission_fee",
            "https://thewalters.org/visit/",
            "Admission to the Walters Art Museum is free every day.",
            True,
        ),
        (
            "admission_fee",
            "https://thewalters.org/visit/",
            "Admission to the Walters Art Museum is free on Sundays.",
            False,
        ),
        ("admission_fee", "https://thewalters.org/", "Admission to the garden is free", False),
    ],
)
def test_the_site_can_say_which_institution_the_fee_belongs_to(
    field: str, url: str, excerpt: str, expected: bool
) -> None:
    ev = evidence(excerpt, url=url)
    [v] = verify([claim(field, "free", ev)], ev, docs={DOC_SHA: excerpt})
    assert v.supported is expected


SECOND_REVIEW = """
    Fridays after 5 p.m. admission is free.
    On Sundays from 10 a.m. to 1 p.m., admission is free.
    First Friday 5-9 p.m.: Free admission
    Members only. Admission is free.
    Sundays only! Free admission!
    Join us this Sunday for Community Day! Admission is free.
    Admission is free. Valid on Sundays.
    Admission is free. Proof of residency required.
    Admission is free. Non-residents pay 25 USD.
    Membership includes: 10% shop discount; free admission; guest passes.
    The Memorial is free to visit. / Museum tickets: adults $33
    Admission to the library is free
    The park is free to enter
    Admission is free *
    | Admission | | Free |
    Admission is free, a donation is required
    Admission is free but tickets are required
"""


@pytest.mark.parametrize("line", SECOND_REVIEW.strip().splitlines())
def test_the_second_review_phrasings_never_confirm_free(line: str) -> None:
    assert not _free("admission_fee", line.strip().replace(" / ", "\n"))


@pytest.mark.parametrize(
    ("quote", "page"),
    [
        ("Free admission", "Membership benefits\nFree admission\n10% off in the shop"),
        ("Free admission", "First Friday of every month\nFree admission"),
        ("Admission: Free", "Jazz in the Garden\nAdmission: Free\nMuseum tickets: $25"),
        ("Admission: Free", "Jazz in the Garden\nAdmission: Free"),
        ("Free admission", "Free admission\nPhiladelphia residents may visit on Sundays."),
        ("Free admission", "Free admission\nAdults $25"),
        ("Admission is free", "Fridays 5-9\nAdmission is free"),
        ("Admission is free", "Admission is free\nPage title: First Friday at the museum"),
    ],
)
def test_a_neighbouring_line_can_withdraw_it(quote: str, page: str) -> None:
    ev = evidence(quote)
    [v] = verify([claim("admission_fee", "free", ev)], ev, docs={DOC_SHA: page})
    assert not v.supported


@pytest.mark.parametrize("field", ["entry", "entrance", "tickets", "pricing", "ticket_pricing"])
def test_a_price_by_another_name_follows_the_rule(field: str) -> None:
    assert not _free(field, "Parking is free. Tickets $25")


@pytest.mark.parametrize("value", ["always free", "free to all", "free for everyone"])
def test_every_way_to_claim_free_follows_the_rule(value: str) -> None:
    assert not _free("admission", f"Parking is {value}. Admission $25", value)
    assert _free("admission", f"Admission is {value}.", value)


@pytest.mark.parametrize(
    ("field", "excerpt", "expected"),
    [
        ("children_under_5_fee", "Children over 5 free", False),
        ("museum_admission_fee", "Admission to the memorial is free", False),
        ("admission_fee", "The museum is free and open to the public.", True),
        ("admission_fee", "Free admission, no tickets required", True),
        ("admission_fee", "Admission is free, but advance reservations are required.", True),
        ("admission_fee", "Admission is free for all ages.", True),
        ("admission_fee", "Admission is free. Closed on Mondays except holidays.", True),
        ("admission_fee", "Tuesday - Sunday 10-5\nAdmission is free", True),
        ("admission_fee", "Admission is free\nWednesday - Sunday 10-5", True),
        ("admission_fee", "Admission is free. Suggested donation $5", True),
        ("admission_fee", "Bring the children and enjoy the day with us.\nFree admission", True),
        ("admission_fee", "For seniors.\nAdmission is free", False),
    ],
)
def test_common_true_wordings_and_their_near_misses(
    field: str, excerpt: str, expected: bool
) -> None:
    assert _free(field, excerpt) is expected


@pytest.mark.parametrize(
    ("field", "title", "expected"),
    [
        ("valley_forge_admission", "Fees & Passes - Valley Forge National Historical Park", True),
        ("gettysburg_battlefield_admission", "Fees - Gettysburg National Military Park", True),
        ("battlefield_admission", "Fees - Gettysburg National Military Park", True),
        ("valley_forge_admission", "Fees - Gettysburg National Military Park", False),
        ("valley_forge_tour_price", "Tours - Valley Forge National Historical Park", False),
    ],
)
def test_the_page_title_can_name_the_place(field: str, title: str, expected: bool) -> None:
    ev = evidence("Admission is free.", url="https://www.nps.gov/x/fees.htm")
    doc = f"Fees\nAdmission is free.\nPage title: {title}"
    [v] = verify([claim(field, "free", ev)], ev, docs={DOC_SHA: doc})
    assert v.supported is expected


def test_every_amount_in_a_price_claim_must_be_in_the_excerpt() -> None:
    value = "$29 for members, $35 for others"
    assert not _free("adult_fee", "Adults $29", value)
    assert _free("adult_fee", "Adults: members $29, others $35", value)


@pytest.mark.parametrize(
    ("field", "url", "title", "page", "expected"),
    [
        ("admission_fee", "911memorial.org", "Visit | 9/11 Memorial & Museum",
         "The Memorial is free and open to the public.", False),
        ("admission_fee", "themorgan.org", "The Morgan Library & Museum",
         "Admission to the library is free.", False),
        ("admission_fee", "themorgan.org", "The Morgan Library & Museum",
         "Admission to the Morgan Library & Museum is free.", True),
        ("admission_fee", "bishopmuseum.org", "Bishop Museum", "Admission to the shop is free.",
         False),
        ("art_institute_admission", "smartmuseum.uchicago.edu", "Smart Museum of Art",
         "Admission is free.", False),
        ("city_museum_admission", "slam.org", "Saint Louis Art Museum", "Admission is free.",
         False),
        ("admission_fee", "x.org", "", "Jazz in the Garden\nAdmission is free.", False),
        ("admission_fee", "x.org", "", "Open House, June 5\nFree admission", False),
        ("admission_fee", "thewalters.org", "Field Trips | The Walters Art Museum",
         "School groups\nAdmission is free.", False),
        ("admission_fee", "x.org", "",
         "Fridays, 5-9 p.m.\nEnjoy music, drinks and art.\nAdmission is free.", False),
        ("admission_fee", "x.org", "", "Thursdays and Fridays, 5-9 p.m.\nAdmission is free", False),
        ("admission_fee", "x.org", "", "Saturday and Sunday, June 5-6\nFree admission", False),
        ("barnes_admission", "guide.org", "Barnes Foundation and Rodin Museum",
         "Rodin Museum\nAdmission is free.", False),
        ("admission_fee", "x.org", "", "Admission is free. Must present EBT card.", False),
        ("admission_fee", "x.org", "", "Admission is free. Offer ends May 31.", False),
        ("admission_fee", "x.org", "",
         "Active-duty military and their families can show ID at the desk. Admission is free.",
         False),
        ("admission_fee", "x.org", "", "Show your library card at the desk. Admission is free.",
         False),
        ("admission_fee", "x.org", "", "Admission is free \u00a7", False),
        ("admission_fee", "x.org", "", "A lecture by Dr. Smith.\nAdmission is free.", False),
        ("admission_fee", "x.org", "", "Everyone else pays $5 less. Admission is free.", False),
        ("admission_fee", "x.org", "", "Free Days\nFree admission", False),
        ("tuition", "x.org", "", "Shipping is free. Tuition $900", False),
        ("tuition", "x.org", "", "Tuition is free.", True),
        ("parking", "x.org", "", "Free parking on site", True),  # a text fact, not a price field
        ("admission_fee", "x.org", "", "Hours\nTuesday - Sunday 10-5\nAdmission is free", True),
        ("admission_fee", "x.org", "",
         "Wednesday 10-5\nThursday 10-8\nFriday 10-5\n"
         "Saturday 10-5\nSunday 10-5\nAdmission is free",
         True),
        ("admission_fee", "x.org", "", "Hours and Admission\nAdmission is free.", True),
    ],
)  # fmt: skip
def test_the_third_review_cases(
    field: str, url: str, title: str, page: str, expected: bool
) -> None:
    quote = page.splitlines()[-1]
    ev = evidence(quote, url=f"https://{url}/visit")
    doc = page + (f"\nPage title: {title}" if title else "")
    [v] = verify([claim(field, "free", ev)], ev, docs={DOC_SHA: doc})
    assert v.supported is expected


@pytest.mark.parametrize(
    ("value", "excerpt", "expected"),
    [
        ("$30", "Adults $25. Last entry 4:30 p.m.", False),
        ("$10", "Adults $25. Open 10 a.m. to 5 p.m.", False),
        ("$12", "Adults $25, children 12 and under $15", False),
        ("$20", "Adults $15-20", True),
        ("$25", "Adults 25 dollars", True),
        ("$25", "Adult 25.00", True),
        ("$10", "Open 10 am daily", False),
    ],
)
def test_a_price_is_an_amount_not_any_number(value: str, excerpt: str, expected: bool) -> None:
    assert _free("adult_fee", excerpt, value) is expected


THIRD_REVIEW = """
    Non-members pay $25 including parking.
    Non-members $25, parking included.
    Non-members pay $25, donations welcome.
    Tourists $25 and free parking.
    Free parking with $25 admission.
    Parking is free, tourists $25.
    Parking $15, admission $25.
    Everyone else pays $25 plus shipping.
    Open with a paid pass.
    Open to EBT cardholders.
    Open to school groups.
    Open for ticketed guests.
    Open daily to pass holders.
    The museum is open to researchers.
    Open by appointment.
    Closed to walk-ins.
    Open to ages 5 and up.
    Open to children of all ages.
    Open for extended hours with a pass.
    $25 per person including parking.
    Tickets per visitor including tax: $25.
    Cost per visitor: $25, parking included.
    Visitors: $25, guest parking free.
    Admission and tours are open by appointment.
    Open to the public every first Friday.
    After guided tours, open to cardholders.
    Visitors with guest parking pay $25.
    Parking $15 or $25 admission.
    Parking $15, $25 for adults.
    Parking $15 and $25 for non-members.
    Parking $15, $25 for the museum's general admission.
    Parking $15, $25, general admission.
    Parking $15, $25 for tourists.
    Parking $15 or $25 to come inside.
    Parking $15 per car, $25 per ticket.
    Parking $15 per car or $25 per bus.
    Entry $25@door.
    Entry $25@door.example.org
    Entry 25@door.example.org dollars, $25.
"""


@pytest.mark.parametrize(
    "after",
    [
        "Please note:\non Sundays only.",
        "Conditions:\nfor members only.",
        "Please note\nmembers only",
        "Contact us\nfor members only",
        "Contact us\nmembers only",
        "Contact us\nguests pay $25",
        "Contact us\nvalid id required",
        "Good to know\nwith a city pass",
        "Plan your visit\nAdults $25",
        "Plan your visit\nNon-members $25",
        "Tickets\nGeneral admission $25",
        "Good to know\nMembers only",
        "Good to know\nResidents only",
        "Contact us\nmembership@example.org\nAdults $25",
    ],
)
def test_a_limit_two_lines_below_withdraws_it(after: str) -> None:
    ev = evidence("Admission is free")
    page = f"Admission is free.\n{after}"
    [v] = verify([claim("admission_fee", "free", ev)], ev, docs={DOC_SHA: page})
    assert not v.supported


@pytest.mark.parametrize("after", THIRD_REVIEW.strip().splitlines())
def test_the_third_review_sentences_withdraw_it(after: str) -> None:
    page = f"Admission is free. {after.strip()}"
    ev = evidence("Admission is free")
    [v] = verify([claim("admission_fee", "free", ev)], ev, docs={DOC_SHA: page})
    assert not v.supported


@pytest.mark.parametrize(
    "after",
    [
        "Parking is $15.",
        "Onsite parking costs $15 per car.",
        "Parking $10, shuttle $5.",
        "$15 parking.",
        "Visitors pay $15 for parking.",
        "Suggested donation: $10.",
        "Shipping is free on orders over $50.",
        "Open daily 9 a.m. to 5 p.m.",
        "Open 10 to 5.",
        "Open to the public.",
        "Open to all visitors.",
        "Open to the public Tuesday through Sunday, 10 to 5.",
        "Closed on Mondays.",
        "Closed for Thanksgiving.",
        "Open to visitors of all ages.",
        "Open for extended hours.",
        "Suggested donation per visitor: $10.",
        "Parking including tax: $15.",
        "Parking is $15 per person plus tax.",
        "Open to the public every day.",
        "Open for 24 hours.",
        "Open to the public from dawn to dusk.",
        "Open to the public daily except Thanksgiving and December 25.",
        "The museum is open to all visitors every Sunday.",
        "Visitor parking: $15.",
        "Parking for guests: $15.",
        "Suggested donation for visitors: $10.",
        "Student parking is $5.",
        "Guided tours are open by appointment.",
        "\nContact us\nmembership@example.org",
        "\nEmail:\nmembership@example.org",
    ],
)
def test_parking_prices_and_opening_hours_do_not_withdraw_it(after: str) -> None:
    page = f"Admission is free. {after}"
    ev = evidence("Admission is free")
    [v] = verify([claim("admission_fee", "free", ev)], ev, docs={DOC_SHA: page})
    assert v.supported


@pytest.mark.parametrize(
    ("field", "value", "quote", "page"),
    [
        ("adult_fee", "$29", "Adults $29", "Adults $29.50"),
        ("adult_fee", "$29", "Adults $29", "Adults $290"),
        ("adult_fee", "$1", "Adults $1", "Adults $1,200"),
        ("adult_admission", "$29", "Adults $29.50", "Adults $29.50"),
        ("adult_admission", "$2", "Adults $29", "Adults $29"),
        ("opening_time", "9", "Open 9:30", "Open 9:30"),
        ("start_date", "1/2/2027", "1/2/2027", "Starts 11/2/2027"),
        (
            "destination_url",
            "https://x.org/visit",
            "https://x.org/visit",
            "https://x.org/visit-old",
        ),
        (
            "destination_url",
            "https://x.org/visit",
            "https://x.org/visit",
            "https://x.org/visit/2019",
        ),
    ],
)
def test_a_value_cut_out_of_a_longer_one_is_not_confirmed(
    field: str, value: str, quote: str, page: str
) -> None:
    ev = evidence(quote)
    assert not verify([claim(field, value, ev)], ev, docs={DOC_SHA: page})[0].supported


@pytest.mark.parametrize(
    ("field", "value", "quote", "page"),
    [
        ("adult_fee", "$29", "Adults $29", "Adults $29.50 at the door. Adults $29 online."),
        ("adult_fee", "$29", "Adults $29", "Adults $29."),
        ("adult_fee", "$29", "$29", "Adults: $29/person"),
        ("adult_admission", "$29", "Adults $29", "Adults $29, children $15"),
        ("opening_time", "9:30", "Open 9:30", "Open 9:30-5:00"),
        ("age_range", "7", "from age 7", "from age 7."),
        ("start_date", "1/2/2027", "1/2/2027", "Starts 1/2/2027."),
        ("destination_url", "https://x.org/visit", "https://x.org/visit", "(https://x.org/visit)."),
        ("destination_url", "https://x.org/visit", "https://x.org/visit", "<https://x.org/visit>"),
        (
            "destination_url",
            "https://x.org/visit",
            "https://x.org/visit",
            "https://x.org/visit\u2014go",
        ),
    ],
)
def test_a_whole_value_is_still_confirmed_whatever_follows_it(
    field: str, value: str, quote: str, page: str
) -> None:
    ev = evidence(quote)
    assert verify([claim(field, value, ev)], ev, docs={DOC_SHA: page})[0].supported


@pytest.mark.parametrize(
    "page", ["a" * 1_000_000, "a " * 500_000, "https://x.org/" + ")" * 1_000_000]
)
def test_a_hostile_page_is_checked_quickly(page: str) -> None:
    ev = evidence("a" if page[0] == "a" else "https://x.org/")
    t0 = time.perf_counter()
    verify(
        [claim("adult_fee", "$1", ev), claim("destination_url", "https://x.org", ev)],
        ev,
        docs={DOC_SHA: page},
    )
    assert time.perf_counter() - t0 < 5


def _stated(field: str, value: str, excerpt: str) -> bool:
    ev = evidence(excerpt)
    [v] = verify(
        [claim(field, value, ev).model_copy(update={"kind": value_kind(field, value)})],
        ev,
        docs={DOC_SHA: excerpt},
    )
    return v.supported


@pytest.mark.parametrize(
    "value",
    [
        "Adults 18-64: $29",
        "Ages 13 and up $29",
        "Ages 13+: $29",
        "65 & older $29.00",
        "Adults (18 and over): 29 dollars",
    ],
)
def test_an_age_in_a_price_claim_is_not_the_price(value: str) -> None:
    assert normalize(value, "money") == "29.00"
    assert _stated("adult_fee", value, f"General admission. {value}.")
    other_age = value.replace("18", "21").replace("13", "16").replace("65", "62")
    assert not _stated("adult_fee", other_age, f"General admission. {value}.")
    other_price = value.replace("29", "31")
    assert not _stated("adult_fee", other_price, f"General admission. {value}.")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("$29-34", "29.00"),
        ("$29/person", "29.00"),
        ("29 (plus $3 fee)", "29.00"),
        ("USD 29", "29.00"),
        ("$1,250.50", "1250.50"),
        ("US$29", "29.00"),
        ("2 for $50", "2.00"),
    ],
)
def test_the_first_price_in_a_claim_is_still_its_price(value: str, expected: str) -> None:
    assert normalize(value, "money") == expected


@pytest.mark.parametrize(
    ("value", "page"),
    [
        ("717-412-5300 (Mon-Fri 9-5)", "Call 717-412-5300 (Mon-Fri 9-5)."),
        ("(717) 412-5300 ext. 12", "Phone (717) 412-5300 ext. 12"),
        ("717-412-5300, option 2", "717-412-5300, option 2"),
        ("1-800-275-8777 (1-800-ASK-USPS)", "Call 1-800-275-8777 (1-800-ASK-USPS)"),
        ("717-412-5300", "Call 717\u2011412\u20115300 today"),
        ("717-412-5300", "Call (717) 412 - 5300 today"),
    ],
)
def test_a_phone_number_with_words_around_it_is_still_that_number(value: str, page: str) -> None:
    assert _stated("phone", value, page)
    assert not _stated("phone", value.replace("5300", "5301").replace("8777", "8778"), page)


def test_an_extension_or_second_number_must_be_on_the_page_too() -> None:
    assert not _stated("phone", "717-412-5300 ext. 13", "Phone 717-412-5300 ext. 12")
    assert not _stated("phone", "717-412-5300 or 212-555-0100", "Phone 717-412-5300")


def test_a_long_run_of_digits_is_read_in_reasonable_time() -> None:
    began = time.perf_counter()
    for text in ("9" * 20000, "1," * 10000, "9 " * 10000):
        _amounts_in(text + "x")
        normalize(text + "x", "phone")
    assert time.perf_counter() - began < 1


@pytest.mark.parametrize(
    ("field", "value", "page"),
    [
        # digits of the number itself, or of another line, are not the extension
        ("phone", "717-412-5300 ext. 717", "Phone 717-412-5300 ext. 12"),
        ("phone", "717-412-5300 ext. 5300", "Phone 717-412-5300"),
        ("phone", "717-412-5300 ext. 1", "Phone 717-412-5300 ext. 12"),
        ("phone", "717-412-5300 ext. 13", "717-412-5300 ext. 12, 717-412-5301 ext. 13"),
        # the price of one age group is not that of another
        ("adult_fee", "Ages 13-17 $29", "Ages 13-17 $19. Ages 18-64 $29."),
        ("adult_fee", "Ages 29 and up $29", "Ages 13 and up $29"),
        ("adult_fee", "$29 (ages 29+)", "Ages 13+ $29"),
        ("adult_fee", "Adults 18-64: $29", "Adults 21-64: $29. Tours 18 minutes."),
    ],
)
def test_a_number_from_elsewhere_in_the_quote_does_not_confirm_the_claim(
    field: str, value: str, page: str
) -> None:
    assert not _stated(field, value, page)


@pytest.mark.parametrize(
    "suffix", ["/person", " each", "-34.50", " per adult", "*", "", " (plus tax)", "/adult."]
)
@pytest.mark.parametrize("amount", ["29", "29.50", "1,250", "1,250.50"])
@pytest.mark.parametrize("mark", ["", "$", "US$", "Adults 18-64: $", "USD "])
def test_a_price_is_read_whole(mark: str, amount: str, suffix: str) -> None:
    want = f"{float(amount.replace(',', '')):.2f}"
    assert normalize(mark + amount + suffix, "money") == want


def test_part_of_a_bare_decimal_is_not_a_price_on_the_page() -> None:
    assert not _stated("adult_fee", "$29", "Adults 29.50/person")
    assert not _stated("adult_fee", "$1", "Adults 1,250/group")


def test_two_sources_with_different_extensions_disagree() -> None:
    def key(value: str) -> str:
        return same_fact_key(value, "phone")

    assert key("717-412-5300 ext. 12") != key("(717) 412-5300 ext. 13")
    assert key("717-412-5300 ext. 12") != key("717-412-5300")
    assert key("717-412-5300, option 2") != key("717-412-5300, option 3")
    assert key("717-412-5300 ext. 12") == key("1 (717) 412-5300 x12")
    assert key("717-412-5300 (Mon-Fri 9-5)") == key("717.412.5300")


_AGES = [
    f"{lead}{low}{gap}{high}{end}"
    for lead in ("", "Ages ", "Adults ", "Youth (")
    for low, high in (("13", "17"),)
    for gap in ("-", "\u2013", "\u2014", "\u2011", " - ", " \u2013 ", " to ")
    for end in (("): ",) if lead.endswith("(") else (": ", " "))
] + [
    "13+ ",
    "Ages 13+: ",
    "13 and up: ",
    "Under 13: ",
    "Age 13: ",
    "13 & older ",
    "13 years and up ",
]


@pytest.mark.parametrize("price", ["$29", "$29.50", "29 dollars", "29.50/person", "US$29"])
@pytest.mark.parametrize("age", _AGES)
def test_a_price_after_an_age_is_read_and_must_be_quoted_with_it(age: str, price: str) -> None:
    want = "29.50" if "29.50" in price else "29.00"
    assert normalize(age + price, "money") == want
    assert _stated("adult_fee", age + price, f"Tickets. {age}{price}. Parking is extra.")
    assert not _stated("adult_fee", age + price, f"{age}$19. 18 to 64: {price}.")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("29.50/person plus $3 booking fee", "29.50"),
        ("Adults 29.50/person plus $3 fee", "29.50"),
        ("Adults 29 plus $3 fee", "29.00"),
        ("29 + $3 fee", "29.00"),
        ("Adults $29, children 5 and under free", "29.00"),
        ("$29 for adults over 18", "29.00"),
        ("29-34", "29.00"),
        ("$29 to $34", "29.00"),
    ],
)
def test_a_later_fee_or_age_is_not_the_price(value: str, expected: str) -> None:
    assert normalize(value, "money") == expected


def test_every_end_of_a_price_range_must_be_in_the_excerpt() -> None:
    assert _stated("adult_fee", "$29-34", "Adults $29-34")
    assert not _stated("adult_fee", "$29-34", "Adults $29-40")
    assert not _stated("adult_fee", "29-34", "Adults $29. Children $34.")


def test_hours_and_dates_do_not_confirm_a_price() -> None:
    assert not _stated("adult_fee", "Open 10-5", "Open 10-5 daily")
    assert not _stated("adult_fee", "$12", "Closed 12/25. Adults $29")
    assert not _stated("adult_fee", "12", "Closed 12/Dec and 4:12 pm")
    assert _stated("adult_fee", "$29.50", "Adults 29.50/person")


@pytest.mark.parametrize("tax", [" + tax", "+tax", " + sales tax", " + fees", " plus tax"])
def test_a_bare_price_with_tax_added_is_on_the_page(tax: str) -> None:
    assert _stated("adult_fee", "$29", f"Adults 29{tax}")
    assert not _stated("adult_fee", "$18", "Adults 18+ $29")
    assert not _stated("adult_fee", "$18", "Adults 18+ welcome")


@pytest.mark.parametrize("money", ["29-34 dollars", "29 to 34 dollars", "$29-34", "29+tax"])
def test_a_price_range_is_not_an_age(money: str) -> None:
    assert normalize("Ages 13+ USD 29", "money") == normalize("18-64: USD 29", "money") == "29.00"
    for more in ("", " ($26 for members)", " at 10 am", " for 2 days", " with 20% off"):
        assert normalize(f"Adults 29-34{more}", "money") == "29.00"
        assert normalize(f"Adults 18-64: 29-34{more}", "money") == "29.00"
    assert normalize(f"{money} plus $3 booking fee", "money") == "29.00"


@pytest.mark.parametrize("code", ["+91 ", "+91-", "+91", "+7 ", "+353 ", "011 91 ", "011-91-"])
def test_a_calling_code_is_part_of_the_number(code: str) -> None:
    foreign = f"{code}717-412-5300"
    assert same_fact_key(foreign, "phone") != same_fact_key("+1 717-412-5300", "phone")
    assert not _stated("phone", "717-412-5300", f"Call {foreign} today")
    assert not _stated("phone", foreign, "Call 717-412-5300 today")
    assert _stated("phone", foreign, f"Call {foreign} today")


@pytest.mark.parametrize(
    "us", ["+1 717-412-5300", "+17174125300", "1-717-412-5300", "+1 (717) 412-5300"]
)
def test_the_us_calling_code_changes_nothing(us: str) -> None:
    assert same_fact_key(us, "phone") == same_fact_key("717-412-5300", "phone")
    assert _stated("phone", us, "Call 717-412-5300") and _stated("phone", "717-412-5300", us)


NO_FEE = (  # each says that admission is free
    "There is no entrance fee",
    "There's no admission fee",
    "There are no entrance fees",
    "No entry fee",
    "No entrance fee is charged",
    "There is no general admission charge",
    "There is no charge for admission",
)


@pytest.mark.parametrize("field", ["admission_fee", "entrance_fee", "adult_fee", "admission"])
@pytest.mark.parametrize("value", ["free", "$0", "There is no entrance fee", "No admission fee"])
@pytest.mark.parametrize("words", NO_FEE)
def test_no_entrance_fee_means_admission_is_free(words: str, value: str, field: str) -> None:
    assert _free(field, f"{words}.", value)


@pytest.mark.parametrize(
    "rest",
    [
        " to the museum.",
        " for all visitors.",
        " every day.",
        ", donations welcome.",
        ". Parking is $15.",
        ".\nFree parking",
        "\nFree parking",
        ".\nOpen daily 9 to 5",
    ],
)
def test_no_entrance_fee_may_stand_beside_what_free_may(rest: str) -> None:
    assert _free("admission_fee", f"There is no entrance fee{rest}")
    assert _free("admission_fee", f"Admission is free{rest}")


# Every phrasing that must not confirm "free", said the other way.
LIMITED = [
    line.strip().replace(" / ", "\n")
    for line in [
        *REVIEWED["admission_fee"].strip().splitlines(),
        *SECOND_REVIEW.strip().splitlines(),
        *(f"Admission is free. {line.strip()}" for line in THIRD_REVIEW.strip().splitlines()),
        *(
            f"Admission is free {limit}"
            for limit in (
                "for members",
                "for children under 5",
                "on Sundays",
                "with a city pass",
                "the first Friday of the month",
                "every day except Monday",
                "after 5 pm",
                "in winter",
                "\nfor members only",
                "\non Sundays",
            )
        ),
    ]
]
SAID_AS_NO_FEE = [
    re.sub(r"admission is free|free admission(?! offer)", words, line, flags=re.IGNORECASE)
    for line in LIMITED
    for words in ("there is no entrance fee", "no admission fee")
    if re.search(r"admission is free|free admission(?! offer)", line, re.IGNORECASE)
]


@pytest.mark.parametrize("excerpt", SAID_AS_NO_FEE)
def test_no_entrance_fee_has_the_limits_of_free(excerpt: str) -> None:
    for value in ("free", "There is no entrance fee", "No admission fee"):
        assert not _free("admission_fee", excerpt, value)
        assert not _free("admission", excerpt, value)


@pytest.mark.parametrize(
    "excerpt",
    [
        "There is no fee",
        "There is no parking fee",
        "There is no booking fee",
        "There is no additional entrance fee",
        "There is no separate admission fee for the exhibition",
        "There is no entrance fee for the garden",
        "There is no entrance fee increase this year",
        "There are no entrance fee refunds",
        "No entrance fee waivers",
        "No entrance fee-free days",
        "It is not true that there is no entrance fee",
        "If there is no entrance fee, enjoy",
        "Is there no entrance fee?",
        "There is no entrance fee, but a vehicle pass is required",
        "There is no entrance fee, but a $30 vehicle permit is required",
        "There is no entrance fee. Vehicles pay $30.",
        "There is no entrance fee for walkers and cyclists",
        "Is there an entrance fee? No, but entry is $5 for cars",
        "There is no entrance fee discount",
    ],
)
def test_other_ways_to_have_no_fee_do_not_make_admission_free(excerpt: str) -> None:
    assert not _free("admission_fee", excerpt)
    assert not _free("adult_fee", excerpt)


@pytest.mark.parametrize("field", ["parking_fee", "certificate_fee", "ferry_adult_fee"])
def test_no_entrance_fee_says_nothing_about_another_fee(field: str) -> None:
    assert not _free(field, "There is no entrance fee")


def test_a_quote_cannot_cut_the_limit_off_no_entrance_fee() -> None:
    quote, page = "There is no entrance fee", "There is no entrance fee on Sundays"
    ev = evidence(quote)
    for field, value in (("admission", quote), ("admission_fee", "free")):
        [v] = verify([claim(field, value, ev)], ev, docs={DOC_SHA: page})
        assert not v.supported


def test_free_and_no_entrance_fee_agree() -> None:
    intent = INTENT.model_copy(update={"success_predicate": ["admission_fee"]})
    a, b = evidence("Admission is free"), evidence("There is no entrance fee")
    claims = [
        claim("admission_fee", "free", a),
        claim("admission_fee", "There is no entrance fee", b),
    ]
    docs = {DOC_SHA: "Admission is free\nThere is no entrance fee"}
    receipt = build_receipt(intent, verify_claims(claims, {a.id: a, b.id: b}, docs, now=NOW), None)
    assert receipt.status == "VERIFIED"


@pytest.mark.parametrize(
    ("field", "value", "excerpt", "expected"),
    [
        # A range is confirmed as a whole, also when its start has no year.
        ("exhibition_dates", "March 1 - June 30, 2027", "March 5 - June 30, 2027", False),
        ("exhibition_dates", "March 1 - June 30, 2027", "On view March 1 – June 30, 2027", True),
        ("deadline_date", "5:00 p.m. on March 15, 2027", "11:59 p.m. on March 15, 2027", False),
        ("deadline_date", "March 15, 2027", "Apply by 5 p.m. on March 15, 2027", True),
        ("deadline_date", "2027-03-15", "Apply by March 15, 2027", True),
        # A value is not found inside a longer word.
        ("status", "open", "The museum will reopen in 2028", False),
        ("status", "open", "The museum is open.", True),
        ("pets", "allowed", "Pets are disallowed", False),
        ("access", "accessible", "The trail is inaccessible", False),
        ("access", "accessible", "The trail is non-accessible", False),
        ("access", "accessible", "All floors are wheelchair-accessible", True),
        ("status", "", "The museum is open.", False),
        ("status", "  ", "The museum is open.", False),
        # The word before it can turn it around.
        ("days_open", "Tuesday and Wednesday", "Closed Tuesday and Wednesday", False),
        ("days_open", "Tuesday and Wednesday", "Closed on Tuesday and Wednesday", False),
        ("closed_days", "Tuesday and Wednesday", "Closed Tuesday and Wednesday", True),
        ("days_open", "closed Tuesday", "Closed Tuesday", True),
        ("reservation", "required", "Reservations are not required", False),
        ("reservation", "required", "Reservations aren't required", False),
        ("reservation", "reservations required", "No reservations required", False),
        ("reservation", "not required", "Reservations are not required", True),
        ("reservation", "required", "Reservations are required", True),
        ("hours", "10 am to 5 pm", "Closed Monday, 10 am to 5 pm", True),
        ("days_open", "Tuesday", "Closed Monday. Tuesday 10 to 5", True),
        ("reservation", "required", "Not required for members. Required for guests", True),
    ],
)
def test_a_text_or_date_value_must_be_what_the_page_says(
    field: str, value: str, excerpt: str, expected: bool
) -> None:
    assert _stated(field, value, excerpt) is expected


TOUCH = ("https://www.pleasetouchmuseum.org/visit/", "Visit", "Admission: $24")
FRANKLIN = ("https://fi.edu/en/tickets", "Tickets | The Franklin Institute", "Adults: $29")
GUIDE = ("https://guide.example/please-touch", "Philadelphia", "Franklin Institute\nAdults: $29")
MFA = ("https://www.mfa.org/tickets", "Museum of Fine Arts Boston", "Adults: $30")
MCNY = ("https://www.mcny.org/visit", "Museum of the City of New York", "Adults: $23")
USCIS = ("https://www.uscis.gov/contactcenter", "Contact Center", "Call 800-375-5283")
USA = ("https://www.usa.gov/phone", "Call us", "Call 1-844-872-4681")
BIRTH = ("https://www.pa.gov/vital/birth-certificates", "Birth Certificates", "The fee is $20")


@pytest.mark.parametrize(
    ("field", "other", "value", "page", "expected"),
    [
        ("franklin_institute_adult_fee", "please_touch_museum_adult_fee", "$24", TOUCH, False),
        ("please_touch_museum_adult_fee", "franklin_institute_adult_fee", "$29", FRANKLIN, False),
        ("mfa_boston_adult_fee", "museum_of_the_city_of_new_york_adult_fee", "$23", MCNY, False),
        ("museum_of_the_city_of_new_york_adult_fee", "mfa_boston_adult_fee", "$30", MFA, False),
        ("uscis_contact_center_phone", "usagov_phone", "1-844-872-4681", USA, False),
        ("death_certificate_fee", "birth_certificate_fee", "$20", BIRTH, False),
        # The right page.
        ("please_touch_museum_adult_fee", "franklin_institute_adult_fee", "$24", TOUCH, True),
        ("franklin_institute_adult_fee", "please_touch_museum_adult_fee", "$29", FRANKLIN, True),
        ("mfa_boston_adult_fee", "museum_of_the_city_of_new_york_adult_fee", "$30", MFA, True),
        ("usagov_phone", "uscis_contact_center_phone", "1-844-872-4681", USA, True),
        ("uscis_contact_center_phone", "usagov_phone", "800-375-5283", USCIS, True),
        ("birth_certificate_fee", "death_certificate_fee", "$20", BIRTH, True),
        # A page about several places names the one it prices.
        ("franklin_institute_adult_fee", "please_touch_museum_adult_fee", "$29", GUIDE, True),
        # The page names neither, or the names do not say whose fact it is.
        ("franklin_institute_adult_fee", "barnes_adult_fee", "$24", TOUCH, True),
        ("adult_fee", "child_fee", "$24", TOUCH, True),
        ("adult_fee", "please_touch_museum_adult_fee", "$24", TOUCH, True),
    ],
)
def test_one_institutions_page_does_not_answer_for_another(
    field: str, other: str, value: str, page: tuple[str, str, str], expected: bool
) -> None:
    url, title, text = page
    ev = evidence(text.split("\n")[-1], url=url)
    made = claim(field, value, ev).model_copy(update={"kind": value_kind(field, value)})
    docs = {DOC_SHA: f"{text}\nPage address: {url}\nPage title: {title}"}
    [v] = verify_claims([made], {ev.id: ev}, docs, now=NOW, compared=[field, other])
    assert v.supported is expected
    # Without a comparison there is no other institution to confuse it with.
    [alone] = verify_claims([made], {ev.id: ev}, docs, now=NOW)
    assert alone.supported


def test_a_negation_outside_the_quote_counts() -> None:
    ev = evidence("Tuesday and Wednesday")
    page = "Closed Tuesday and Wednesday\nOpen Thursday through Monday"
    [v] = verify([claim("days_open", "Tuesday and Wednesday", ev)], ev, docs={DOC_SHA: page})
    assert not v.supported


@pytest.mark.parametrize("field", ["admission_fee", "admission"])
@pytest.mark.parametrize("other", ["Admission is free", "$0", "Free admission", "No admission fee"])
def test_every_spelling_of_free_is_one_answer(field: str, other: str) -> None:
    intent = INTENT.model_copy(update={"success_predicate": [field]})
    a, b = evidence("Admission is free"), evidence("Free admission")
    claims = [
        c.model_copy(update={"kind": value_kind(field, c.value)})
        for c in (claim(field, "free", a), claim(field, other, b))
    ]
    docs = {DOC_SHA: "Admission is free\nFree admission"}
    receipt = build_receipt(intent, verify_claims(claims, {a.id: a, b.id: b}, docs, now=NOW), None)
    assert receipt.status == "VERIFIED"


def test_a_claim_from_the_other_institutions_page_does_not_block_the_right_one() -> None:
    fields = ["franklin_institute_adult_fee", "please_touch_museum_adult_fee"]
    intent = INTENT.model_copy(
        update={"task_type": "COMPARE", "success_predicate": ["franklin_institute_adult_fee"]}
    )
    verified = []
    for (url, title, text), sha in ((FRANKLIN, "a" * 64), (TOUCH, "b" * 64)):
        ev = evidence(text, url=url, sha=sha)
        docs = {sha: f"{text}\nPage address: {url}\nPage title: {title}"}
        made = claim(fields[0], text.split(": ")[1], ev)
        verified += verify_claims([made], {ev.id: ev}, docs, now=NOW, compared=fields)
    assert [v.supported for v in verified] == [True, False]
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "VERIFIED" and [c.value for c in receipt.confirmed] == ["$29"]
    alone = build_receipt(intent, verified[1:], None)
    assert alone.status == "PARTIAL" and not alone.confirmed


# How several pages settle one field. The first live run read up to three pages per task and any
# disagreement, even a guide site's, left the field unconfirmed.
def _settled(
    pages: list[tuple[str, str, str]],
    *,
    field: str = "adult_fee",
    task: Literal["FIND", "NAVIGATE", "EXTRACT"] = "FIND",
    origins: tuple[str, ...] = ("https://museum.example",),
) -> Receipt:
    """pages: (address, text, the value the model read there); the whole text is the quote."""
    intent = Intent(task_type=task, success_predicate=[field], allowed_origins=list(origins))
    evs, docs, claims = {}, {}, []
    for n, (url, doc, value) in enumerate(pages):
        ev = evidence(doc, url=url, sha=f"{n:064d}")
        evs[ev.id], docs[ev.doc_sha256] = ev, doc
        claims.append(claim(field, value, ev))
    return build_receipt(intent, verify_claims(claims, evs, docs, now=NOW), None)


OWN, GUIDE = "https://www.museum.example/visit", "https://guide.example/museum"


@pytest.mark.parametrize("own_first", [True, False])
def test_the_organizations_own_page_outranks_a_guide(own_first: bool) -> None:
    pages = [(OWN, "Adults $29", "$29"), (GUIDE, "Adults $25", "$25")]
    receipt = _settled(pages if own_first else pages[::-1])
    assert receipt.status == "VERIFIED"
    assert [c.value for c in receipt.confirmed] == ["$29"]
    assert [(c.value, c.reason) for c in receipt.uncertain] == [
        ("$25", "the official page says otherwise")
    ]


def test_two_own_pages_that_disagree_confirm_nothing() -> None:
    receipt = _settled(
        [(OWN, "Adults $29", "$29"), ("https://museum.example/faq", "Adults $25", "$25")]
    )
    assert receipt.status == "PARTIAL" and receipt.confirmed == []


def test_a_guide_alone_does_not_confirm_when_the_own_site_is_known() -> None:
    receipt = _settled([(GUIDE, "Adults $25", "$25")])
    assert receipt.status == "PARTIAL" and receipt.confirmed == []
    assert receipt.uncertain[0].reason == "not on the organization's own site"
    assert _settled([(GUIDE, "Adults $25", "$25")], origins=()).status == "VERIFIED"
    assert _settled([(GUIDE, "Adults $25", "$25")], task="EXTRACT").status == "VERIFIED"


def test_the_own_site_is_matched_by_whole_host_names() -> None:
    def status(url: str, origin: str) -> str:
        return _settled([(url, "Adults $29", "$29")], origins=(origin,)).status

    assert status("https://tickets.museum.example/", "museum.example/visit") == "VERIFIED"
    assert status("https://museum.example/", "https://www.museum.example/") == "VERIFIED"
    assert status("https://notmuseum.example/", "https://museum.example") == "PARTIAL"
    assert status("https://museum.example.guide.test/", "https://museum.example") == "PARTIAL"
    assert status("https://museum.example/", "example") == "VERIFIED"  # not a site: ignored


def test_an_unproven_repeat_of_the_value_does_not_undo_it() -> None:
    receipt = _settled(
        [
            (OWN, "Admission is free.", "free"),
            ("https://museum.example/b", "Free parking.", "free"),
        ],
        field="admission",
    )
    assert receipt.status == "VERIFIED" and len(receipt.confirmed) == 1
    assert receipt.uncertain == []


def test_an_unproven_other_value_of_the_own_site_still_blocks() -> None:
    receipt = _settled([(OWN, "Ask at the desk", "$35"), (GUIDE, "Adults $25", "$25")])
    assert receipt.status == "PARTIAL" and receipt.confirmed == []


def test_two_own_pages_that_both_answer_give_the_first_but_not_verified() -> None:
    first, second = "https://museum.example/visit", "https://museum.example/tickets"
    receipt = _settled(
        [(first, f"Page address: {first}", first), (second, f"Page address: {second}", second)],
        field="destination_url",
        task="NAVIGATE",
    )
    assert receipt.status == "PARTIAL"
    assert [c.value for c in receipt.confirmed] == [first]
    assert [(c.value, c.reason) for c in receipt.uncertain] == [
        (second, "another page may answer this too")
    ]
    assert receipt.next_action == {"label": "Open destination", "url": first}


def test_a_page_that_was_read_comes_before_a_link_to_one_that_was_not() -> None:
    portal, page = "https://portal.example/", "https://museum.example/tickets"
    home = "https://museum.example/"
    receipt = _settled(
        [(home, f"{portal}", portal), (page, f"Page address: {page}", page)],
        field="destination_url",
        task="NAVIGATE",
    )
    assert [c.value for c in receipt.confirmed] == [page] and receipt.status == "PARTIAL"
    links = _settled(
        [(home, portal, portal), (page, f"{home}x", f"{home}x")],
        field="destination_url",
        task="NAVIGATE",
    )
    assert links.confirmed == []  # two links, neither opened: no reason to prefer one


def test_unknown_sites_that_disagree_on_a_destination_confirm_nothing() -> None:
    a, b = "https://a.example/", "https://b.example/"
    receipt = _settled(
        [(a, f"Page address: {a}", a), (b, f"Page address: {b}", b)],
        field="destination_url",
        task="NAVIGATE",
        origins=(),
    )
    assert receipt.confirmed == []


def test_an_official_page_outranks_a_guide_only_when_the_own_site_is_unknown() -> None:
    gov = "https://parks.example.gov/fees"
    pages = [(gov, "Adults $29", "$29"), (GUIDE, "Adults $25", "$25")]
    assert _settled(pages, origins=()).status == "VERIFIED"
    assert _settled(pages).confirmed == []  # another body's page about the museum
    assert _settled(pages[:1]).status == "VERIFIED"


_PARK = "Fees & Passes - {} (U.S. National Park Service)"
_VAFO = (
    "valley_forge_national_historical_park_entrance_fee",
    "www.nps.gov",
    _PARK.format("Valley Forge National Historical Park"),
)
_COURT = (
    "supreme_court_building_admission_fee",
    "www.supremecourt.gov",
    "Visiting the Court - Supreme Court of the United States",
)
_WALTERS = ("walters_art_museum_admission_fee", "thewalters.org", "Visit | The Walters Art Museum")
_SMITH = ("smith_memorial_playground_fee", "www.smithplayground.org", "Smith Playground")
_GETT = (
    "gettysburg_battlefield_admission_fee",
    "www.nps.gov",
    _PARK.format("Gettysburg National Military Park"),
)
_BARNES = (
    "barnes_foundation_children_12_and_under_fee",
    "www.barnesfoundation.org",
    "Plan Your Visit | Barnes Foundation",
)
_AQUA = ("children_four_and_under_fee", "aqua.org", "Visit | National Aquarium")


@pytest.mark.parametrize(
    "where,quote",
    [
        (_VAFO, "Valley Forge National Historical Park does not charge an entrance fee."),
        (_VAFO, "This park does not charge an entrance fee."),
        (_VAFO, "We don't charge admission."),
        (_VAFO, "Entrance to the park is free."),
        (_VAFO, "Entrance to Valley Forge National Historical Park is free."),
        (_VAFO, "The park is free and open to the public."),
        (_VAFO, "There is no fee to enter the park."),
        (_VAFO, "There is no entrance fee for the park."),
        (_VAFO, "No entrance fee is charged at this park."),
        (_VAFO, "Entrance fees are not charged."),
        (_GETT, "There is no fee to visit the battlefield."),
        (_GETT, "Gettysburg National Military Park is FREE to enter."),
        (_COURT, "There is no admission fee."),
        (_COURT, "Admission to the Supreme Court Building is free."),
        (_COURT, "There is no charge to visit the Supreme Court Building."),
        (_WALTERS, "The Walters Art Museum is free to all."),
        (_SMITH, "Admission is free!"),
        (_SMITH, "Smith Playground is always free!"),
        (_BARNES, "Children 12 and under: Free"),
        (_BARNES, "Free for children 12 and under"),
        (_AQUA, "Children 4 and under: Free"),
        (_AQUA, "| Children (4 and under) | Free |"),
        (_AQUA, "Children four and under are free."),
    ],
)
def test_plain_ways_to_say_free(where: tuple[str, str, str], quote: str) -> None:
    """The second live run dropped every one of its "free" answers; these wordings were rejected
    for a word of the institution's name, a number written out or a verb."""
    field, host, title = where
    assert quoted_free(field, quote, f"{quote}\nPage title: {title}", host)


@pytest.mark.parametrize(
    "where,quote",
    [
        (
            _VAFO,
            "Valley Forge National Historical Park does not charge an entrance fee on Sundays.",
        ),
        (_VAFO, "The park does not charge an entrance fee for members."),
        (_VAFO, "The park does not charge a parking fee."),
        (_VAFO, "There is no fee to park."),
        (_VAFO, "There is no fee to enter the parking lot."),
        (_VAFO, "There is no fee to enter the park with a pass."),
        (_VAFO, "There is no fee to enter the park on fee free days."),
        (_VAFO, "There is no fee to enter Independence National Historical Park."),
        (_VAFO, "Does the park not charge an entrance fee?"),
        (_VAFO, "Entrance fees are not charged for children."),
        (_VAFO, "Entrance fees are not charged after 5 pm."),
        (_VAFO, "Entrance fees are not refundable."),
        (_VAFO, "The park film is free."),
        (_VAFO, "Parking at the park is free."),
        (_VAFO, "The park shuttle is free to all."),
        (_VAFO, "The park does not charge an entrance fee.\nWeekdays only."),
        (_GETT, "Gettysburg National Military Park is free for military families."),
        (_COURT, "The courtroom lectures are free to all."),
        (_COURT, "The building next door is free."),
        (_WALTERS, "The Walters Art Museum is free to all members."),
        (_WALTERS, "The Walters Art Museum is free to all on Thursdays."),
        (_WALTERS, "The Walters Art Museum shop is free to all."),
        (_WALTERS, "The Walters Art Museum app is free."),
        (_SMITH, "Smith Playground parking is always free!"),
        (_SMITH, "Smith Playground is free on Mondays."),
        (_SMITH, "The memorial is free!"),
        (_SMITH, "is free to all"),
        (_BARNES, "Children 5 and under: Free"),
        (_BARNES, "Children 12 and over: Free"),
        (_BARNES, "Free for children 12 and under on Sundays"),
        (_BARNES, "Family art kits are free for children 12 and under"),
        (_BARNES, "Family art kits: free for children 12 and under"),
        (_BARNES, "Art classes\nFree for children 12 and under"),
        (_BARNES, "Free for children 12 and under of members"),
        (_AQUA, "Children 3 and under: Free"),
        (_AQUA, "Children 4 and under: Free with a paying adult"),
        (("museum_membership_fee", "museum.org", "Membership | Museum"), "Admission is free."),
        (("zoo_camp_fee", "zoo.org", "Camp | The Zoo"), "Admission is free."),
        (("penn_museum_tour_fee", "penn.museum", "Tours | Penn Museum"), "Admission is free."),
    ],
)
def test_plain_free_wordings_keep_every_limit(where: tuple[str, str, str], quote: str) -> None:
    field, host, title = where
    assert not quoted_free(field, quote, f"{quote}\nPage title: {title}", host)


@pytest.mark.parametrize(
    "after,expected",
    [
        ("The America the Beautiful Pass can be bought at the visitor center.", True),
        ("Annual passes are sold here.", True),
        ("Annual pass holders.", False),
        ("An annual pass is required.", False),
        ("Free with an annual pass.", False),
        ("Buy a pass at the desk.", False),
        ("Access is restricted to annual pass owners.", False),
        ("Entry is limited to annual pass owners, and annual passes are sold here.", False),
        ("Annual passes are available to members.", False),
        ("Buy an annual pass to enter.", False),
        ("The annual pass is for sale online.", True),
    ],
)
def test_a_pass_on_sale_is_not_a_condition(after: str, expected: bool) -> None:
    field, host, title = _VAFO
    quote = "There is no entrance fee."
    page = f"{quote}\n{after}\nPage title: {title}"
    assert quoted_free(field, quote, page, host) is expected


def _receipt(
    pages: list[tuple[str, str, str]],
    *,
    field: str = "barnes_adult_fee",
    origins: tuple[str, ...] = ("https://www.barnesfoundation.org",),
    named: str | None = None,
) -> tuple[list[tuple[str, str]], list[tuple[str, str | None]]]:
    """(address, value, page text) for each page; what is confirmed and what is not, with why."""
    evs = [
        evidence(said, url=url).model_copy(
            update={"id": uuid.uuid4(), "doc_sha256": f"{i:064x}", "excerpt": said}
        )
        for i, (url, _, said) in enumerate(pages)
    ]
    claims = [claim(field, page[1], ev) for page, ev in zip(pages, evs, strict=True)]
    intent = Intent(task_type="FIND", success_predicate=[field], allowed_origins=[*origins])
    docs = {ev.doc_sha256: ev.excerpt for ev in evs}
    verified = verify_claims(claims, {ev.id: ev for ev in evs}, docs, now=NOW)
    receipt = build_receipt(intent, verified, None, named=named)
    return (
        [(c.url or "", c.value) for c in receipt.confirmed],
        [(c.value, c.reason) for c in receipt.uncertain],
    )


_VISIT = "https://www.barnesfoundation.org/plan-your-visit"
_PRESS = "https://www.barnesfoundation.org/press/press-releases/free-arts-app"


def test_an_old_page_does_not_confirm_a_price_alone() -> None:
    page = (_PRESS, "$22", "Adults $22")
    assert _receipt([page]) == ([], [("$22", "only an old, news or group page says this")])
    assert _receipt([page], named=_PRESS) == ([(_PRESS, "$22")], [])  # the person asked for it


def test_an_old_page_does_not_overrule_the_current_one() -> None:
    now, old = (_VISIT, "$30", "Adults $30"), (_PRESS, "$22", "Adults $22")
    for pages in ([now, old], [old, now]):
        assert _receipt(pages) == ([(_VISIT, "$30")], [("$22", "a more current page differs")])


def test_an_old_page_can_still_give_an_address() -> None:
    page = (_PRESS, "2025 Benjamin Franklin Parkway", "Visit 2025 Benjamin Franklin Parkway")
    assert _receipt([page], field="barnes_address")[0] == [(_PRESS, page[1])]


@pytest.mark.parametrize(
    "url,ours",
    [
        ("https://woodmeremuseum.org/visit", True),
        ("https://www.woodmereartmuseum.org/visit", True),
        ("https://woodmere-tickets.org/visit", False),
        ("https://artmuseum.org/visit", False),
        ("https://museumsofphiladelphia.org/woodmere", False),
        ("https://woodmere.museumguide.org/visit", False),
    ],
)
def test_a_site_named_after_the_institution_is_its_own(url: str, ours: bool) -> None:
    """The model had guessed another address for it, so nothing else could be confirmed."""
    confirmed, _ = _receipt(
        [(url, "$15", "Adults $15")],
        field="woodmere_art_museum_adult_fee",
        origins=("https://woodmereartgallery.org",),
    )
    assert bool(confirmed) is ours


@pytest.mark.parametrize(
    "value,page,expected",
    [
        ("1-855-411-CFPB", "Call (855) 411-CFPB (2372)", True),
        ("1-855-411-2372", "Call 1-855-411-CFPB today", True),
        ("(855) 411-2372", "Call (855) 411-CFPB (2372)", True),
        ("1-844-USA-GOV1", "Call 1-844-USAGOV1 (1-844-872-4681)", True),
        ("1-844-872-4681", "Call 1-844-USA-GOV1", True),
        ("1-855-411-2373", "Call 1-855-411-CFPB", False),
        ("1-855-411-CFPB", "Call 1-855-412-CFPB", False),
        ("855-411-2372", "Room 855 411 Open", False),
    ],
)
def test_a_phone_number_spelled_with_letters(value: str, page: str, expected: bool) -> None:
    ev = evidence(page)
    [v] = verify([claim("cfpb_phone", value, ev)], ev, docs={DOC_SHA: page})
    assert v.supported is expected


def test_a_number_given_twice_with_and_without_the_country_code() -> None:
    page = "Call (855) 411-CFPB (1-855-411-2372)"
    ev = evidence(page)
    [v] = verify([claim("cfpb_phone", page[5:], ev)], ev, docs={DOC_SHA: page})
    assert v.supported
    assert same_fact_key(page[5:], "phone") == same_fact_key("855-411-2372", "phone")


@pytest.mark.parametrize("site", ["newmuseum.org", "yorkmuseum.org", "cityofnewmuseum.org"])
def test_a_site_with_part_of_the_name_is_another_institution(site: str) -> None:
    confirmed, _ = _receipt(
        [(f"https://{site}/visit", "$25", "Adults $25")],
        field="museum_of_the_city_of_new_york_adult_fee",
        origins=("https://www.mcny.org",),
    )
    assert confirmed == []


def test_one_phone_number_in_letters_and_digits_is_one_answer() -> None:
    assert same_fact_key("1-855-411-CFPB", "phone") == same_fact_key("(855) 411-2372", "phone")


@pytest.mark.parametrize(
    "value,expected",
    [
        ("222 N 20th Street, Philadelphia, PA 19103", True),
        ("222 N 20th Street Philadelphia PA 19103", True),
        ("222 N 20th Street, Philadelphia, PA 19104", False),
        ("22 N 20th Street, Philadelphia, PA 19103", False),
        ("222 N 20th, Philadelphia", False),
    ],
)
def test_an_address_may_add_the_commas_between_its_lines(value: str, expected: bool) -> None:
    page = "222 N 20th Street\nPhiladelphia, PA 19103"
    ev = evidence(page)
    [v] = verify([claim("main_entrance_address", value, ev)], ev, docs={DOC_SHA: page})
    assert v.supported is expected


def test_a_long_line_beside_the_statement_is_read_quickly() -> None:
    quote = "Admission is free."
    started = time.perf_counter()
    quoted_free("park_fee", quote, f"{quote}\n{'annual ' * 40_000}\nPage title: x", "x.org")
    assert time.perf_counter() - started < 2


_BMA = (
    "baltimore_museum_of_art_general_admission_fee",
    "artbma.org",
    "Frequently Asked Questions - BMA",
)
_NELSON = (
    "nelson_atkins_museum_of_art_admission_fee",
    "nelson-atkins.org",
    "Visit | The Nelson-Atkins Museum of Art",
)
_HOFU = (
    "hopewell_furnace_national_historic_site_admission_fee",
    "www.nps.gov",
    _PARK.format("Hopewell Furnace National Historic Site"),
)
_KIDS = (
    "barnes_foundation_child_admission_fee",
    "www.barnesfoundation.org",
    "Plan Your Visit | Barnes Foundation",
)
# What real pages say around it: other visitors' business, not a limit on this statement.
_BESIDE = """Backpacks and umbrellas must be left in the lockers near the entrance.
Groups of 10 or more should call two weeks ahead.
{}
Become a member today and support our work.
The first floor is accessible to wheelchairs."""


@pytest.mark.parametrize(
    "where,quote",
    [
        (
            _VAFO,
            "Valley Forge National Historical Park is open year-round, has no entrance fees, and "
            "welcomes around two million visitors each year.",
        ),
        (
            _GETT,
            "The Gettysburg battlefield is FREE to visit and is open daily (weather permitting) "
            "from 30 minutes before sunrise to 30 minutes after sunset.",
        ),
        (_HOFU, "There are no entrance fees for visiting Hopewell Furnace National Historic Site."),
        (_HOFU, "There is no admission fee and no passes are required."),
        (_BMA, "General admission to the BMA is always free."),
        (_NELSON, "Admission to the museum is currently free"),
        (
            _NELSON,
            "Admission is free, but timed tickets help the museum control capacity numbers.",
        ),
        (_NELSON, "The museum is open at no charge to all visitors."),
        (_KIDS, "Children (12 and under) | Free"),
        (_COURT, "Admission is free."),
        (_WALTERS, "Admission to the museum is free."),
    ],
)
def test_free_as_real_pages_say_it(where: tuple[str, str, str], quote: str) -> None:
    """The third live run dropped these: a word outside the list, or a neighbour's cue word."""
    field, host, title = where
    for page in (quote, _BESIDE.format(quote)):
        assert quoted_free(field, quote, f"{page}\nPage title: {title}", host), page


@pytest.mark.parametrize(
    "where,quote,before,after",
    [
        (_VAFO, "The park has no entrance fees on Sundays.", "", ""),
        (_VAFO, "The park has no entrance fees, and welcomes members for free tours.", "", ""),
        (_VAFO, "There are no entrance fees for visiting Independence Hall.", "", ""),
        (_VAFO, "There are no entrance fees for visiting school groups.", "", ""),
        (_VAFO, "Admission to most park sites is free.", "", ""),
        (_HOFU, "There is no admission fee and a pass is required.", "", ""),
        (_BMA, "General admission to the MFA is always free.", "", ""),
        (_BMA, "General admission to the BMA shop is always free.", "", ""),
        (_NELSON, "Admission is free, as long as you arrive before noon.", "", ""),
        (_NELSON, "Admission is free, but you must be a member.", "", ""),
        (_NELSON, "Admission is free, but visitors from other states pay.", "", ""),
        (_NELSON, "Admission is free and is offered to members.", "", ""),
        (_NELSON, "Admission is free, but tickets are $5 at weekends.", "", ""),
        (_NELSON, "Admission is currently free for members.", "", ""),
        (_NELSON, "General admission is free and included with your ticket purchase.", "", ""),
        (_KIDS, "Children (5 and under) | Free", "", ""),
        (_KIDS, "Children (12 and over) | Free", "", ""),
        (_NELSON, "Admission is free.", "Join us for the opening of our summer show.", ""),
        (_NELSON, "Admission is free.", "This Saturday we celebrate the harvest.", ""),
        (_NELSON, "Admission is free.", "Members", ""),
        (_NELSON, "Admission is free.", "On First Fridays the museum stays open late.", ""),
        (_NELSON, "Admission to the museum is free.", "On Sundays we thank our neighbours.", ""),
        (_NELSON, "Admission to the museum is free.", "", "Thursdays"),
        (_NELSON, "Admission to the museum is free.", "", "Please bring proof of address."),
        (_NELSON, "Admission to the museum is free.", "", "This offer runs through March."),
        (_NELSON, "Admission to the museum is free.", "", "Non-residents pay the full price."),
        (_NELSON, "Admission to the museum is free.", "", "A ticket is needed at weekends."),
        (_NELSON, "Admission to the museum is free.", "", "Visitors must show a library card."),
        (_NELSON, "Admission to the museum is free.", "", "Adults pay $18."),
    ],
)
def test_free_as_real_pages_limit_it(
    where: tuple[str, str, str], quote: str, before: str, after: str
) -> None:
    field, host, title = where
    page = "\n".join(line for line in (before, quote, after) if line)
    assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host)


_HOUSE = ("greer_mansion_admission_fee", "www.greermansion.org", "Visit | Greer Mansion")
_FAR_OFF = "Admission is free.\nPicnics.\nRoses.\nOaks.\nElms.\n"


@pytest.mark.parametrize(
    "page,free",
    [
        # Prices of other things, elsewhere on the page, say nothing about getting in.
        (_FAR_OFF + "Guided tours: $5 per person\nPhotography permit $150", True),
        (_FAR_OFF + "Harbor film (22 min) | $6\nSpecial exhibitions: adults $12", True),
        (_FAR_OFF + "Car park: $4 all day", True),
        # A price of getting in, however far away, means that "free" is for some people or days.
        ("Admission is free.\nPicnics are welcome.\nWe have a shop.\nRoses.\nOaks.\n$12", False),
        ("Admission is free.\nPicnics are welcome.\nWe have a shop.\nRoses.\nTickets $12", False),
        ("Admission is free.\nPicnics are welcome.\nWe have a shop.\nWed-Sun 10-5, $12", False),
        ("Admission is free.\nPicnics are welcome.\nWe have a shop.\nAdults: $9, tours: $5", False),
        ("Admission is free.\nPicnics are welcome.\nWe have a shop.\n19 and over\n$20", False),
        # A tour of the place itself is the way in.
        ("Mansion tours: $18 adults, $9 students\nAdmission is free.", False),
        # One part of the place, under its own heading.
        ("The Gardens\nEight acres of roses.\nThere is no charge for admission.", False),
        ("The Mansion\nBuilt in 1890.\nThere is no charge for admission.", True),
    ],
)
def test_free_is_read_against_every_price_on_the_page(page: str, free: bool) -> None:
    field, host, title = _HOUSE
    quote = next(line for line in page.split("\n") if "dmission" in line)
    assert quoted_free(field, quote, f"{page}\nPage title: {title}", host) is free


@pytest.mark.parametrize(
    "title,before,quote,free",
    [
        ("Opening Party: Threads of Light | Greer Mansion", "", "Admission: Free", False),
        ("Film Series | Greer Mansion", "", "There is no admission charge.", False),
        ("Harvest Supper - Greer Mansion", "", "Admission is free.", False),
        ("Visit | Greer Mansion", "Every other Sunday", "Admission is free.", False),
        ("Visit | Greer Mansion", "Saturday, March 14, 6 to 9 pm", "Admission is free.", False),
        ("Visit | Greer Mansion", "Every other Sunday in the hall", "Admission is free.", False),
        ("Hours & Admission | Greer Mansion", "", "Admission is free.", True),
        ("Plan Your Visit - Greer Mansion", "", "There is no admission charge.", True),
        ("Greer Mansion", "", "Admission: Free", True),
        # Naming the place, it is about the place wherever it stands.
        ("Harvest Supper - Greer Mansion", "", "Admission to Greer Mansion is always free.", True),
    ],
)
def test_a_bare_free_is_about_what_its_page_is_about(
    title: str, before: str, quote: str, free: bool
) -> None:
    field, host, _ = _HOUSE
    page = f"{before}\n{quote}" if before else quote
    assert quoted_free(field, quote, f"{page}\nPage title: {title}", host) is free


_LIMITING = """after sunset|before noon|for members|for children|for county residents|with a pass
with your library card|on Sundays|in January|during the festival|until June 1|if you book a tour
when you buy lunch|by invitation|courtesy of your membership|thanks to your library card
thanks to your city pass|for the first hundred visitors|with any purchase"""
_OWING = """there is a mandatory donation|a donation is mandatory|we expect a donation
a payment is due at the desk|there is a surcharge|you must be a member|we ask for proof of address
a deposit is payable|there is a minimum donation|donations are obligatory|there is a levy
we charge at weekends|entry is by membership|a ticket is compulsory|there is a cover charge
visitors are asked to pay at the gift shop|we have a suggested price"""
_NEXT = """Available only to children aged 12 and under.|Available to children aged 12 and under.
Offered to families who live in the county.|Tours: $5, adults: $20|Tours: $5; adults: $20
Tours $5, adults $20|Tours $5, $20 admission|Guided tours $5 and tickets $20|Reserved for members.
Limited to people who live in Springfield.|This is for people who hold a library card.
Film $6. Adults $20.|Film $6 / Museum $20|Applies to everyone who lives here and to nobody else."""


@pytest.mark.parametrize("limit", re.split(r"[|\n]", _LIMITING))
@pytest.mark.parametrize(
    "shape",
    [
        "Admission is free {}.",
        "Admission is free ({}).",
        "Admission is free, {}.",
        "Admission is free and open {}.",
        "There is no admission fee {}.",
        "Admission is free. {}.",
        "{}, admission is free.",
    ],
)
def test_a_limit_counts_wherever_it_stands(shape: str, limit: str) -> None:
    field, host, title = _HOUSE
    page = shape.format(limit)
    assert not quoted_free(field, page, f"{page}\nPage title: {title}", host)


@pytest.mark.parametrize("owed", re.split(r"[|\n]", _OWING))
@pytest.mark.parametrize("joint", [", but ", ", and ", " but ", "; ", " (", ", though ", ", so "])
def test_free_with_something_to_pay_is_not_free(joint: str, owed: str) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free{joint}{owed}{')' if '(' in joint else ''}."
    assert not quoted_free(field, page, f"{page}\nPage title: {title}", host)


@pytest.mark.parametrize("after", re.split(r"\||\n", _NEXT) + ["Tours: $5 | Adults: $20"])
def test_the_next_sentence_can_take_it_back(after: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free."
    for page in (f"{quote}\n{after}", f"{quote} {after}", f"{after}\n{quote}"):
        assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host), page


@pytest.mark.parametrize(
    "quote,free",
    [
        ("Admission fees and free parking", False),
        ("Free parking and admission fees", False),
        ("Admission information and free wifi", False),
        ("Admission and parking are free.", True),
        ("Free admission and parking", True),
        ("Free admission and free parking", True),
    ],
)
def test_free_belongs_to_what_it_stands_with(quote: str, free: bool) -> None:
    field, host, title = _HOUSE
    assert quoted_free(field, quote, f"{quote}\nPage title: {title}", host) is free


@pytest.mark.parametrize(
    "page",
    [
        "Admission is free, but the grounds are for hotel guests.",
        "Admission is free, but the building is a private club.",
        "Admission is free, but capacity is by lottery.",
        "Admission is free thanks to the Smith Foundation for students.",
        "Admission is free thanks to a grant for local schools.",
        "Admission is free.\nFrom May we will charge $10.",
        "Admission is free.\nGeneral admission: ten dollars",
        "Admission is free.\nAdults 10,- EUR",
        "Admission is free.\nTour + admission: $15",
        "Admission is free.\nGuided tour required.",
        "Admission is free.\nVisits are by guided tour ($12).",
        "Admission is free.\nA tour ticket is needed to enter.",
        "Admission is free.\nOutside those hours the usual price applies.",
        "Admission is free.\nPicnics are welcome.\nRoses.\nOaks.\nOaks.\nEveryone else pays.",
        "Admission is free.\nPicnics welcome.\nRoses.\nOaks.\nElms.\nEntry by guided tour only.",
    ],
)
def test_more_ways_to_take_free_back(page: str) -> None:
    field, host, title = _HOUSE
    quote = page.split("\n")[0]
    assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host)


@pytest.mark.parametrize(
    "page,free",
    [
        ("Admission is free, but you can enter from 5pm to 8pm.", False),
        ("Admission is free, but you can only see the lobby.", False),
        ("Admission is free and you can visit the first week of May.", False),
        ("Admission is free, you can come once a month.", False),
        ("Admission is free (tickets allow entry to two rooms).", False),
        ("Admission is free (for one hour the doors are open).", False),
        ("Admission is free (on request rooms are open).", False),
        ("Admission is free, weather permitting.", False),
        ("Standard admission fee: Free", True),
        ("Regular admission price: Free", True),
        ("Admission is free.\nThe regular admission price applies to groups.", False),
        ("Admission is free.\nRegular admission price: $12", False),
        ("Admission is free.\nPicnics.\nRoses.\nOaks.\nElms.\nVisitor parking\n$15", True),
        ("Admission is free.\nPicnics.\nRoses.\nOaks.\nElms.\nVisitor admission\n$15", False),
        ("Admission is free.\nPicnics.\nRoses.\nOaks.\nElms.\nParking and admission\n$15", False),
    ],
)
def test_free_beside_what_you_can_do_and_usual_prices(page: str, free: bool) -> None:
    field, host, title = _HOUSE
    quote = page.split("\n")[0]
    assert quoted_free(field, quote, f"{page}\nPage title: {title}", host) is free


_PARK = ("smith_park_admission_fee", "smithpark.org", "Visit | Smith Park")
_VALLEY = (
    "valley_forge_national_historical_park_entrance_fee",
    "www.nps.gov",
    "Fees & Passes - Valley Forge National Historical Park (U.S. National Park Service)",
)


@pytest.mark.parametrize(
    "where,quote,page,free",
    [
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Guided tours\nAdults $5\nChildren $3", True),
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Guided tours\nOaks\nAdults $5", False),
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Tours and admission\nAdults $5", False),
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Admission and tours\nAdults $5", False),
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Tickets, tours\nAdults $5", False),
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Tours\nExhibitions\nAdults $5", False),
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Mansion tours\nAdults $5", False),
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Guided tours\nAdults $5\nAdmission $9", False),
        (_HOUSE, "Admission is free.", f"{_FAR_OFF}Visit\nAdults $5", False),
        (_HOUSE, "Admission is free.", "Admission is free.\nNo tours are required.", True),
        (_HOUSE, "Admission is free.", "Admission is free.\nNo tour tickets are needed.", True),
        (_HOUSE, "Admission is free.", "Admission is free.\nTours are not required.", True),
        (_HOUSE, "Admission is free.", "Admission is free.\nTours are required.", False),
        (_HOUSE, "Admission is free.", "Admission is free.\nNo exceptions: tours required.", False),
        (_PARK, "Admission is free.", "The Park\nAdmission is free.", True),
        (_PARK, "Admission is free.", "The Zoo\nAdmission is free.", False),
        (_VALLEY, "Entrance is free.", "The Park\nEntrance is free.", True),
    ],
)
def test_what_does_not_take_free_back(
    where: tuple[str, str, str], quote: str, page: str, free: bool
) -> None:
    field, host, title = where
    assert quoted_free(field, quote, f"{page}\nPage title: {title}", host) is free


@pytest.mark.parametrize(
    "more,free",
    [("Museum admission: $10", True), ("Tour tickets: $10", False), ("Tours $10", False)],
)
def test_the_price_of_getting_in_says_nothing_about_a_free_tour(more: str, free: bool) -> None:
    quote = "Tour tickets are free."
    page = f"{quote}\nPicnics.\nRoses.\nOaks.\nElms.\n{more}\nPage title: Visit | Greer Mansion"
    assert quoted_free("tour_ticket_price", quote, page, "www.greermansion.org") is free


_BY = """by lottery|by ballot|on request|through its club|with a sponsor|by the back door on Sundays
in small groups of members|via the hotel|under supervision|who sign up"""
_SIDE = """and welcomes visitors|and welcomes two million visitors|and is open
and the mansion is open|but timed tickets help visitors|and visitors of all ages are welcome"""


@pytest.mark.parametrize("by", re.split(r"[|\n]", _BY))
@pytest.mark.parametrize("side", re.split(r"[|\n]", _SIDE))
def test_a_side_remark_is_harmless_only_as_a_whole(side: str, by: str) -> None:
    field, host, title = _HOUSE
    for start in ("Greer Mansion has no entrance fees,", "Admission is free,"):
        quote = f"{start} {side} {by}."
        assert not quoted_free(field, quote, f"{quote}\nPage title: {title}", host), quote


_CHARGED = """There is a mandatory $10 surcharge.|A $10 surcharge applies.|Mandatory $5 levy.
Wristband $12|Cover: $10|A deposit of $20 is payable.|$10 contribution expected|Pay $10 at the desk.
Timed pass $4|Booking fee $2"""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _CHARGED))
def test_a_price_nobody_explains_may_be_the_price_of_getting_in(more: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free."
    for page in (f"{quote}\n{more}", f"{more}\n{quote}", f"{_FAR_OFF}{more}"):
        assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host), page


def test_a_named_statement_stands_beside_a_general_one() -> None:
    field, host, _ = _HOUSE
    named = "Admission to Greer Mansion is always free."
    for quote in (named, f"{named} Admission is free.", f"Admission is free. {named}"):
        page = f"{quote}\nPage title: Harvest Supper - Greer Mansion"
        assert quoted_free(field, quote, page, host), quote
    alone = "Admission is free."
    page = f"{alone}\nPage title: Harvest Supper - Greer Mansion"
    assert not quoted_free(field, alone, page, host)


@pytest.mark.parametrize(
    "piece",
    ["thanks to a ", "no guided tours ", "1,", "1.", "guided tours\n", "Admission is free. "],
)
def test_a_long_line_beside_free_is_read_quickly(piece: str) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{piece * 5000}\nPage title: {title}"
    start = time.perf_counter()
    quoted_free(field, "Admission is free.", page, host)
    assert time.perf_counter() - start < 2


_REQUIRES = """You must be a member of the museum.
Every visitor over the age of ten must show a ticket.
Please note that a membership in the friends of the mansion is needed for this.
The grounds and the mansion are for members and their families on most days of the year.
We ask that all of our visitors present proof of where they live.
This offer ends when the last of the renovation work is complete.
Groups of more than ten people have to arrange their visit with the office.
A mandatory gift of $10 is due.|A gift of $10 is required.|A minimum donation of $5 is due.
A compulsory $3 for parking and entry.|A gift of $10 per person"""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _REQUIRES))
def test_a_requirement_counts_however_long_its_sentence_is(more: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free."
    for page in (f"{quote}\n{more}", f"{more}\n{quote}", f"{quote} {more}"):
        assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host), page


@pytest.mark.parametrize(
    "quote,more",
    [
        ("Tour tickets: $0", ""),
        ("Tour tickets are free.", "Picnics.\nRoses.\nOaks.\nElms.\nTour tickets: $0"),
    ],
)
def test_nothing_is_not_another_price_for_the_tour(quote: str, more: str) -> None:
    page = f"{quote}\n{more}\nPage title: Visit | Greer Mansion"
    assert quoted_free("tour_ticket_price", quote, page, "www.greermansion.org")


_NOT_HOUSE_RULES = """Backpacks must be left with your membership card.|Bags are for members only.
Dogs must be members of the club.|Food must be purchased first.|Bags must be shown with a ticket.
Groups of 10 or more must call, everyone else needs a pass.|Groups of 10 or more should pay ahead.
Become a member today for entry.|Join today to visit.|Become a member today, then come in.
Strollers must be returned by residents of the county.|Photography must be for students."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _NOT_HOUSE_RULES))
def test_a_house_rule_may_not_say_who_comes_in(more: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free."
    for page in (f"{quote}\n{more}", f"{more}\n{quote}"):
        assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host), page


_NOT_HOURS = """All visitors need a permit from the Prairie Alliance. Permits cost $12 a year.
You need a wristband.|Everyone needs a parks pass.|Combo with laser show: $13|Permits cost $12.
We open early, at 8 am, on the third Saturday of each month.
Second Saturday, 8-10 a.m., before we open to the public|Heritage Open Days
Heritage Open Days, 11-14 September|The trust opened it to paying visitors.
Food bank Fridays|At 10 am we open at our standard rates.|Eleanor Dorrance opens her home"""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _NOT_HOURS))
def test_open_is_not_always_about_opening_hours(more: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free."
    for page in (f"{quote}\n{more}", f"{more}\n{quote}"):
        assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host), page


_WITH_OPEN = """You must buy a tour to visit while the mansion is open.
Visitors buy a wristband while we are open.|The mansion opens for those who book a tour.
When open, the mansion is seen with a guide.|We open the doors once your tour is paid.
Tours: 5 USD, adults: 20 USD|Tours 5 euros, adults 20 euros|Tour 5 pounds and entry 20 pounds
Film: 6 dollars; adults: 20 dollars"""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _WITH_OPEN))
def test_a_requirement_or_price_in_other_words_still_counts(more: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free."
    for page in (f"{quote}\n{more}", f"{more}\n{quote}"):
        assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host), page
    if re.search(r"\d", more):
        assert not quoted_free(field, quote, f"{_FAR_OFF}{more}\nPage title: {title}", host), more


@pytest.mark.parametrize("dash", ["\u2014", " \u2014 ", " - ", ": ", " \u2013 ", " "])
@pytest.mark.parametrize("rest", ["provided you have a membership card", "if you live here"])
def test_not_only_on_sundays_hides_nothing(dash: str, rest: str) -> None:
    field, host, title = _HOUSE
    for start in ("not only on Sundays", "not just at weekends", "no matter when you come"):
        quote = f"Admission is free, {start}{dash}{rest}."
        assert not quoted_free(field, quote, f"{quote}\nPage title: {title}", host), quote


_HARMLESS = """Backpacks must be left in lockers|Strollers must be left at street level
Groups of 10 or more should call two weeks ahead|Become a member today|No tickets are required
Tickets are not needed|No library card is needed|You do not need a pass|No payment is required
No surcharge applies|The first floor is accessible to wheelchairs"""
_THEN = """and all guests must arrive on Sundays|and visitors pay at the gate|on Sundays|for members
but adults pay|when you live here|if you are a member|and entry is for students|before noon
until June|while you hold a card|and everyone else pays|before your membership runs out
once you have joined|as long as your pass is valid"""


@pytest.mark.parametrize("then", re.split(r"[|\n]", _THEN))
@pytest.mark.parametrize("harmless", re.split(r"[|\n]", _HARMLESS))
def test_what_is_exempt_does_not_exempt_what_follows(harmless: str, then: str) -> None:
    field, host, title = _HOUSE
    more = f"{harmless} {then}"
    if harmless == "Backpacks must be left in lockers" or "Strollers" in harmless:
        if then in ("on Sundays", "before noon", "until June"):
            return  # when bags are checked says nothing about when it is free
    quote = "Admission is free."
    for page in (f"{quote}\n{more}.", f"{more}.\n{quote}"):
        assert not quoted_free(field, quote, f"{page}\nPage title: {title}", host), page
    quote = f"Admission is free, {more[0].lower()}{more[1:]}."
    assert not quoted_free(field, quote, f"{quote}\nPage title: {title}", host), quote


@pytest.mark.parametrize("word", ["when", "if", "while", "as long as", "where", "once", "on days"])
@pytest.mark.parametrize("rest", ["tickets are not sold", "tickets are not required"])
def test_a_condition_before_a_disclaimer_stays(word: str, rest: str) -> None:
    field, host, title = _HOUSE
    for quote in (f"Admission is free, {word} {rest}.", f"Admission is free {word} {rest}."):
        assert not quoted_free(field, quote, f"{quote}\nPage title: {title}", host), quote


@pytest.mark.parametrize(
    "quote,more",
    [
        ("Admission is free.", "\nNo payment is required."),
        ("Admission is free.", "\nNo surcharge applies."),
        ("Standard admission fee: $0", ""),
        ("Admission is free.", _FAR_OFF[18:] + "Photography permits require a $150 payment."),
        ("Admission is free.", _FAR_OFF[18:] + "Boat rentals: $20 deposit."),
        ("Admission is free.", _FAR_OFF[18:] + "Regular admission price: $0"),
    ],
)
def test_nothing_owed_and_other_peoples_deposits_keep_it_free(quote: str, more: str) -> None:
    field, host, title = _HOUSE
    assert quoted_free(field, quote, f"{quote}{more}\nPage title: {title}", host)


_SAYS_NO_LIMIT = """Know before you go|Before you come|Admission Rates
Expect crowds. Lines form early.
You will not pay an entrance fee.|You never pay to come in.|Visitors pay nothing.
You won't pay again for a whole year.|Walk in without paying.|From the Director
In the area|Each tour lasts about 45 minutes."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _SAYS_NO_LIMIT))
def test_sentences_that_limit_nothing_keep_it_free(more: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free."
    page = f"{quote}\n{more}\nPage title: {title}"
    assert quoted_free(field, quote, page, host), page


_STILL_LIMITS = """You will not pay an entrance fee on Sundays.|Members never pay.|Before noon
You never pay before noon on weekdays.|Visitors pay nothing with a pass.|From 11am rates apply.
You won't pay if you live here.|At 10 am our standard rates begin.|In the evenings|From May
We expect a gift of you.|Children pay nothing, adults pay."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _STILL_LIMITS))
def test_the_same_words_with_a_limit_still_count(more: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free."
    page = f"{quote}\n{more}\nPage title: {title}"
    assert not quoted_free(field, quote, page, host), page


_PRICES_OTHER_THINGS = """Gift shop: $5 postcards.|Guided tours are available at standard rates.
Gift cards from $25.|Guided tours are offered daily at regular prices.|Workshops: standard rates.
Boat rentals: $20 minimum.|Parking is at the usual rate.|Audio guides are at full price."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _PRICES_OTHER_THINGS))
def test_what_other_things_cost_elsewhere_keeps_it_free(more: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host), page


_PRICES_GETTING_IN = """A gift of $5 is expected.|Standard rates apply.|Suggested gift: $5
On tour days standard rates apply.|During exhibitions the usual price applies.
Mansion tours are at standard rates.|Tours are included in the regular admission price.
Guided tours are free, visitors pay standard rates.|A mandatory tour is $5.|Cover charge $5
Evenings are at the regular price.|Tours are at standard rates for everyone else."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _PRICES_GETTING_IN))
def test_what_getting_in_costs_elsewhere_still_counts(more: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{more}\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host), page


_NOT_PLAIN_ADVICE = """Visit before your membership runs out.|Arrive before your pass runs out.
You never pay once you have joined.|You will not pay an entrance fee if you walk.
Nobody pays until the summer.|Come before your card expires.|Know before you go: members only.
Walk in without paying once your card is stamped.|Visitors pay nothing with a voucher."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _NOT_PLAIN_ADVICE))
def test_advice_with_a_condition_in_it_still_counts(more: str) -> None:
    field, host, title = _HOUSE
    for page in (f"Admission is free.\n{more}", f"{more}\nAdmission is free."):
        page = f"{page}\nPage title: {title}"
        assert not quoted_free(field, "Admission is free.", page, host), page


def test_an_amount_in_a_link_is_not_a_price() -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}https://greermansion.org/donate?amount=$25\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host)
    page = f"{_FAR_OFF}Adults $25 https://greermansion.org/tickets\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host)


@pytest.mark.parametrize("lead", ["Regular price", "Admission:", "Tours", "$5", "Visits by", "No"])
def test_long_runs_of_spaces_take_no_time(lead: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{lead}{' ' * 60_000}unknown\nPage title: {title}"
    started = time.perf_counter()
    quoted_free(field, "Admission is free.", page, host)
    assert time.perf_counter() - started < 1


_ROWS_OF_OTHER_THINGS = ["Parking\nCars $15", "Gift shop\nPostcards $5\nMugs $12", "Cafe:\nSoup $6"]
_ROWS_OF_ADMISSION = """Parking\\nCars $15\\nAdults $20|Parking\\nCars $15\\nDay ticket $9
Gift shop\\nCars $15|Gift shop\\nWristband $12|Parking and entry\\nCars $15|Shop\\nCafe\\nCars $15
Parking\\nCars $15 including entry|Gift shop\\nOpen daily\\nSoup $6|Cafe\\nVisitors $8"""


@pytest.mark.parametrize("rows", _ROWS_OF_OTHER_THINGS)
def test_rows_under_an_extra_are_prices_of_it(rows: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{rows}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize("rows", re.split(r"[|\n]", _ROWS_OF_ADMISSION))
def test_rows_that_may_be_admission_still_count(rows: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{rows}\nPage title: {title}".replace("\\n", "\n")
    assert not quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize(
    "about,free",
    [
        *(
            (t, True)
            for t in ("Visitor Information", "Hours of Operation", "Opening Times", "FAQs")
        ),
        *((t, True) for t in ("Directions & Parking", "Frequently Asked Questions", "Contact Us")),
        *((t, True) for t in ("Tickets & Pricing", "Visitor Guide", "Accessibility")),
        *(
            (t, False)
            for t in ("Film Series", "Members Night", "Harvest Fair", "Summer Hours Gala")
        ),
    ],
)
def test_a_title_of_visitor_information_is_no_other_event(about: str, free: bool) -> None:
    field, host, _ = _HOUSE
    page = f"Admission is free.\nPage title: {about} | Greer Mansion"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize(
    "more,free",
    [
        *(
            (m, True)
            for m in ("Due to renovations, use the side door.", "Large crowds are expected.")
        ),
        *((m, True) for m in ("Delays are expected on Main Street.", "Closed Monday due to snow.")),
        *((m, False) for m in ("Payment is due on arrival.", "A donation is expected.")),
        *((m, False) for m in ("Guests are expected to buy lunch.", "$5 is due at the door.")),
        *((m, False) for m in ("Fees are due.", "A gift is expected.", "It is expected of all.")),
    ],
)
def test_due_and_expected_count_only_when_something_is_owed(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize(
    "limit", ["5pm-8pm", "5pm\u20138pm", "18+", "10-12", "12/25", "first 50", "2027"]
)
@pytest.mark.parametrize(
    "form", ["( {} )", "({})", ", {}", "- {}", "\u00b7 {}", ": {}", "; {}", "| {}"]
)
def test_a_number_beside_free_may_limit_it(limit: str, form: str) -> None:
    field, host, title = _HOUSE
    quote = f"Admission is free {form.format(limit)}.".replace(" ,", ",").replace(" ;", ";")
    assert not quoted_free(field, quote, f"{quote}\nPage title: {title}", host), quote


@pytest.mark.parametrize(
    "more,free",
    [
        ("Adults: $10 payable at the door.", True),
        ("Adults pay a mandatory $10.", True),
        ("Children: $2 payable at the door.", False),
        ("A mandatory $2 is payable at the door.", False),
        ("Adults and children: $10 payable at the door.", False),
    ],
)
def test_what_others_must_pay_leaves_children_free(more: str, free: bool) -> None:
    _, host, title = _HOUSE
    quote = "Admission is free for children."
    page = f"{quote}\n{more}\nPage title: {title}"
    assert quoted_free("greer_mansion_child_admission_fee", quote, page, host) is free


@pytest.mark.parametrize(
    "line,free",
    [
        ("Tour tickets are free, parking $5.", True),
        ("Tour tickets are free, films $5.", True),
        ("Tour tickets are free; tours on Sunday $5.", False),
        ("Tour, film: $5.", False),
        ("Tour and parking $5.", False),
        ("Tour tickets are free, $5 at the door.", False),
    ],
)
def test_an_amount_beside_a_tour_counts_for_what_it_buys(line: str, free: bool) -> None:
    _, host, title = _HOUSE
    page = f"Tour tickets are free.\nPicnics.\nRoses.\nOaks.\nElms.\n{line}\nPage title: {title}"
    assert quoted_free("tour_ticket_price", "Tour tickets are free.", page, host) is free


@pytest.mark.parametrize("item", ["parking $5 ", "parking $5, ", "$5 parking ", "locker $1 | "])
def test_a_long_list_of_prices_takes_no_time(item: str) -> None:
    field, host, title = _HOUSE
    started = time.perf_counter()
    quoted_free(field, "Admission is free.", f"{_FAR_OFF}{item * 5_000}\nPage title: {title}", host)
    assert time.perf_counter() - started < 1


_CONDITIONS = """provided that|whenever|given that|assuming|except when|only when|so long as|on days
in months when|in case|supposing|because on Sundays|during weeks when|for members|on Sundays"""
_DISCLAIMERS = """tickets are not required|passes are not needed|no tickets are required
no library card is needed|you do not need a ticket|no payment is required|the museum is open"""


@pytest.mark.parametrize("condition", re.split(r"[|\n]", _CONDITIONS))
@pytest.mark.parametrize("disclaimer", re.split(r"[|\n]", _DISCLAIMERS))
def test_any_condition_before_a_disclaimer_counts(condition: str, disclaimer: str) -> None:
    field, host, title = _HOUSE
    for joint in (", ", " ", " - ", " ("):
        quote = f"Admission is free{joint}{condition} {disclaimer}{')' if '(' in joint else ''}."
        assert not quoted_free(field, quote, f"{quote}\nPage title: {title}", host), quote


@pytest.mark.parametrize("which", ["Sunday", "weekday", "member", "winter", "second"])
@pytest.mark.parametrize(
    "form",
    [
        "You do not need a {} pass.",
        "{} passes are not required.",
        "No {} card is needed.",
        "No {} payment is required.",
        "You do not need to buy {} tickets.",
    ],
)
def test_waiving_one_kind_of_ticket_is_not_waiving_all(which: str, form: str) -> None:
    field, host, title = _HOUSE
    more = form.format(which)
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host), page


_NOTHING_TO_BUY = """You do not need to buy tickets.|You don't need to buy a ticket.
Visitors do not need to book tickets.|You do not have to buy a ticket in advance.
You do not need a ticket.|No advance tickets are required.|Timed entry tickets are not required."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _NOTHING_TO_BUY))
def test_no_ticket_to_buy_keeps_it_free(more: str) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host), page


_GROUPS = [
    ("greer_mansion_child_admission_fee", "Children (12 and under) are free"),
    ("greer_mansion_child_admission_fee", "Children are free"),
    ("greer_mansion_senior_admission_fee", "Seniors are free"),
    ("greer_mansion_member_admission_fee", "Members are free"),
    ("greer_mansion_student_admission_fee", "Admission is free for students"),
]


@pytest.mark.parametrize(
    "limit", ["5pm-8pm", "5pm\u20138pm", "10:00-12:00", "12/25", "10-12", "2027"]
)
@pytest.mark.parametrize("form", [", ({})", " ({})", ", {}", "; {}", " - {}"])
@pytest.mark.parametrize("field,said", _GROUPS)
def test_a_time_limits_what_is_free_for_a_group_too(
    field: str, said: str, form: str, limit: str
) -> None:
    _, host, title = _HOUSE
    quote = f"{said}{form.format(limit)}."
    assert not quoted_free(field, quote, f"{quote}\nPage title: {title}", host), quote


@pytest.mark.parametrize(
    "field,quote",
    [
        ("greer_mansion_child_admission_fee", "Children (12 and under) are free."),
        ("greer_mansion_child_under_5_admission_fee", "Children under 5 are free."),
    ],
)
def test_the_age_of_a_group_is_no_limit_on_it(field: str, quote: str) -> None:
    _, host, title = _HOUSE
    assert quoted_free(field, quote, f"{quote}\nPage title: {title}", host), quote


_DENIED = """No guided tour is required to enter.|No tour is needed to visit.
No tours are required for entry.
No payment is required to enter.|Optional donations of $5, no payment is required.
The suggested $5 donation is not mandatory.|Donations of $5 are welcome but not obligatory.
A $5 donation is suggested, not required."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _DENIED))
def test_what_the_page_says_is_not_required_is_not(more: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host), page


_NOT_DENIED = """No guided tour is required to enter on Sundays.|A guided tour is required to enter.
No tour is required to enter the shop.|Donations of $5, payment is required.
The $5 donation is mandatory.|No payment is required for members, $5 donation expected of others.
No tour is required for members.|A $5 donation is not optional."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _NOT_DENIED))
def test_a_partial_denial_leaves_the_requirement(more: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{more}\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host), page


_NO_PRICE = """The restoration was funded by a $500,000 grant.|We raised $750 last spring.
The house was built for $12,000 in 1890.|A $2.5 million renovation begins soon.
The society won a $500 prize.|The annual budget is $90,000."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _NO_PRICE))
def test_an_amount_nobody_pays_to_get_in_keeps_it_free(more: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host), page


_STILL_A_PRICE = """Adults $25, thanks to a $500,000 grant children are free.|Entry is $15.
Thanks to a $5,000 grant, visitors pay only $5.|The $5 fee funds the restoration.
We raised $750 and now charge $5."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _STILL_A_PRICE))
def test_a_price_beside_a_grant_still_counts(more: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{more}\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize(
    "more,free",
    [
        ("Buy souvenirs in our gift shop.", True),
        ("You can buy snacks and drinks at the cafe.", True),
        ("Buy postcards from the museum store.", True),
        ("Buy your wristband at the gift shop.", False),
        ("Buy tickets in our gift shop.", False),
        ("You must buy lunch at the cafe.", False),
        ("Buy souvenirs in our gift shop to enter.", False),
        ("Buy a guidebook at the shop for entry.", False),
        ("Buy something in the shop and visit.", False),
        ("Buy a day pass at the shop.", False),
    ],
)
def test_an_invitation_to_shop_is_no_requirement(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize(
    "more,free",
    [
        ("You do not need to pay admission.", True),
        ("You don't have to pay to visit.", True),
        ("Visitors do not pay admission here.", True),
        ("Pay nothing.", True),
        ("You do not need to pay admission on Sundays.", False),
        ("You don't have to pay to visit the shop.", False),
        ("Visitors do not pay admission here if they live in town.", False),
        ("Visitors pay admission here.", False),
        ("Pay nothing with a pass.", False),
        ("You need to pay admission.", False),
    ],
)
def test_a_whole_sentence_that_nobody_pays_keeps_it_free(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize("start,piece", [("$1", ",000"), ("$", "1"), ("$1", "000,"), ("$1.", "0")])
def test_a_very_long_number_takes_no_time(start: str, piece: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{start}{piece * 15_000}0\nPage title: {title}"
    started = time.perf_counter()
    quoted_free(field, "Admission is free.", page, host)
    assert time.perf_counter() - started < 1


@pytest.mark.parametrize(
    "more,free",
    [
        ("You can book a tour online.", True),
        ("Visitors may also book a guided tour in advance.", True),
        ("Book a guided tour online.", True),
        ("You must book a tour online.", False),
        ("Book a visit online.", False),
        ("You can book a tour online to enter.", False),
        ("You can only visit if you book a tour.", False),
        ("Book a mansion tour online.", False),
        ("You can book a tour of the mansion.", False),
    ],
)
def test_a_tour_one_can_book_is_no_requirement(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


_JOINED_LIMITS = """access is limited to Sundays|the mansion is open to cardholders
visits are on Sundays|entrance is on Sundays|it is free on Sundays|children get in on weekends
residents enter at noon|the doors close to non-residents|today is a free day
seniors enter on Tuesdays|the house opens on the first Sunday|a pass is needed"""
_RULES = """Backpacks must be left in lockers|Strollers must be left at street level
Groups of 10 or more should call two weeks ahead|Become a member today
Large bags are not allowed|Photography is fine|Dogs are welcome|Coats can be checked"""


@pytest.mark.parametrize("rule", re.split(r"[|\n]", _RULES))
@pytest.mark.parametrize("limit", re.split(r"[|\n]", _JOINED_LIMITS))
def test_a_limit_joined_to_a_house_rule_counts(rule: str, limit: str) -> None:
    field, host, title = _HOUSE
    for joined in (f"{rule} and {limit}.", f"{rule}, {limit}.", f"{rule} {limit}."):
        page = f"Admission is free.\n{joined}\nPage title: {title}"
        assert not quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize(
    "more",
    [
        "For today.",
        "For all visitors today.",
        "Today",
        "Today.",
        "For everyone today",
        "For today and today only",
        "For a visit today",
        "For general admission today.",
        "For opening hours.",
    ],
)
@pytest.mark.parametrize("quote", ["Admission is free.", "Greer Mansion admission is free."])
def test_free_for_today_is_not_free(quote: str, more: str) -> None:
    field, host, title = _HOUSE
    page = f"{quote}\n{more}\nPage title: {title}"
    assert not quoted_free(field, quote, page, host), page


@pytest.mark.parametrize(
    "more,free",
    [
        ("No regular admission fees apply.", True),
        ("There are no standard admission charges.", True),
        ("There is no regular admission fee.", True),
        ("Regular admission fees apply.", False),
        ("No regular admission fees apply on Sundays.", False),
        ("No regular admission fees apply for members.", False),
        ("There are no discounts on standard admission charges.", False),
        ("No exceptions: standard admission charges apply.", False),
    ],
)
def test_no_usual_price_is_no_price(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    for page in (f"{_FAR_OFF}{more}", f"Admission is free.\n{more}"):
        page = f"{page}\nPage title: {title}"
        assert quoted_free(field, "Admission is free.", page, host) is free or (
            "Sundays" in more or "members" in more
        ), page
    if not free:
        assert not quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize(
    "quote,free",
    [
        ("Tour tickets: $0, parking $5.", True),
        ("Tour tickets are $0, parking $5.", True),
        ("Tour tickets: $0, $5 at weekends.", False),
        ("Tour tickets: $0 for members, others $5.", False),
        ("Tour tickets: $5, parking $0.", False),
    ],
)
def test_a_zero_price_stays_with_what_it_buys(quote: str, free: bool) -> None:
    _, host, title = _HOUSE
    page = f"{quote}\nPage title: {title}"
    assert quoted_free("tour_ticket_price", quote, page, host) is free, page


@pytest.mark.parametrize(
    "what",
    ["your sticker", "a badge", "a Sunday voucher", "one item", "the day's button", "a token"],
)
def test_only_plain_goods_are_an_invitation_to_shop(what: str) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\nBuy {what} in our gift shop.\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize(
    "field,quote,free",
    [
        ("five_and_under_admission_fee", "Admission is free for ages five and under.", True),
        ("5_and_under_admission_fee", "Admission is free for ages 5 and under.", True),
        ("admission_fee", "Admission is free.", False),
        ("one_world_admission_fee", "Admission is free.", False),
        ("9_11_admission_fee", "Admission is free.", False),
    ],
)
def test_only_an_age_sets_the_adult_price_aside(field: str, quote: str, free: bool) -> None:
    _, host, title = _HOUSE
    page = f"{quote}{_FAR_OFF.removeprefix('Admission is free.')}Adults: $10.\nPage title: {title}"
    assert quoted_free(f"greer_mansion_{field}", quote, page, host) is free, page


@pytest.mark.parametrize(
    "more,free",
    [
        ("The cafe is closed while renovations are not yet complete.", True),
        ("The lift is out of order while parts are not available.", True),
        ("Entry is free while tickets are not sold.", False),
        ("While tickets are not sold.", False),
        ("Admission stays that way while the mansion is not finished.", False),
        ("The mansion is free while it is not finished.", False),
    ],
)
def test_while_not_counts_only_about_getting_in(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize(
    "more,free",
    [
        ("Adults $10 for a guided tour.", True),
        ("Adults: $10 for a guided tour, children $5 for a guided tour.", True),
        ("Adults $10 for a mansion tour.", False),
        ("Adults $10 for a guided tour of the mansion.", False),
        ("Adults $10 for entry and a guided tour.", False),
        ("Adults $10 for a guided tour and entry.", False),
        ("Adults $10 for a guided tour, children $5.", True),
        ("Adults $10 for a guided tour, admission $5.", False),
        ("Adults $10 for a guided tour. Children $5.", False),
        ("Adults $10 for a guided tour, including admission.", False),
        ("Adults $10 for a visit.", False),
        ("Adults pay $10 for a guided tour to get in.", False),
    ],
)
def test_a_price_said_to_be_for_a_tour_is_for_the_tour(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


_LONG = "which is on the far side of the wide old lawn behind the tall yew hedge and the long low "
_LONG += "brick wall by the small round pond where ducks swim "
_WITH_ADMISSION = """$5 parking + {}admission.|$5 parking {}and admission.
Parking $5 {}with admission.|$5 for parking {}and entry.
$5 parking {}for children to enter.|Parking $5 {}and entry.
$5 for parking {}plus a ticket.|$8 audio guide {}and admission.|Tours $5 and {}entry $10.
Tours $5, {}entry $10.|Films $5, {}adults $20.|Adults {}USD 5.|Admission {}USD 12."""


@pytest.mark.parametrize("gap", ["", " " * 130, _LONG])
@pytest.mark.parametrize("line", re.split(r"[|\n]", _WITH_ADMISSION))
def test_a_price_that_also_lets_you_in_counts_however_far_apart(line: str, gap: str) -> None:
    field, host, title = _HOUSE
    quote = "Admission is free for children."
    if "dults" not in line:  # what adults pay says nothing about children
        page = f"{quote}\n{line.format(gap)}\nPage title: {title}"
        assert not quoted_free("greer_mansion_child_admission_fee", quote, page, host), page
    for start in ("Admission is free.\n", _FAR_OFF):
        page = f"{start}{line.format(gap)}\nPage title: {title}"
        assert not quoted_free(field, "Admission is free.", page, host), page


_PARKING_ONLY = """$5 parking.|Parking is $5.|Parking $5 and admission is free.
$5 for parking per car.|Parking $5 for visitors.|Audio guide $5.|Parking USD 5."""
_NOTHING_TO_PAY = """Adults: 0 USD.|Admission: 0 dollars.|Admission: $0.00|Adults 0 EUR
Admission 0.00 pounds."""


@pytest.mark.parametrize("line", re.split(r"[|\n]", f"{_PARKING_ONLY}\n{_NOTHING_TO_PAY}"))
def test_a_parking_or_zero_price_still_does_not(line: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{line}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize("line", ["Adults: 10 USD.", "Admission: 20 dollars.", "Adults 1.0 EUR"])
def test_ten_is_not_zero(line: str) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{line}\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host), page


_PAID_EXTRAS = """Paid parking is available nearby.|Paid parking is available.
Paid street parking is available near the museum.|Paid guided tours are also available.
Paid lockers are available on site.|Pay for parking at the kiosk.|Parking is paid."""
_PAID_ENTRY = """Paid parking is required.|Paid entry is available.
Paid tickets are available online.
Paid parking is available to members.|Paid parking is available and entry is paid.
Paid mansion tours are available.|Pay for parking and entry at the kiosk.|Pay at the kiosk.
Paid visitors get a wristband.|Paid parking is available only on Sundays, when it is free.
Pay for parking at the kiosk to enter.|Parking is paid with admission.|Paid."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _PAID_EXTRAS))
def test_a_paid_extra_keeps_admission_free(more: str) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize("more", re.split(r"[|\n]", _PAID_ENTRY))
def test_anything_else_paid_may_be_the_way_in(more: str) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize(
    "place,host,title,free",
    [
        ("oak_ridge_gardens", "www.greermansion.org", "Visitor Information | Greer Mansion", False),
        ("green_river_estate", "www.greermansion.org", "Visit | Greer Mansion", False),
        ("city_old_mint", "www.greermansion.com", "Visit | Greer Mansion", False),
        ("academy_row_theatre", "www.greermansion.org", "Visit | Greer Mansion Art", False),
        ("academy_row_theatre", "www.art.org", "Visit", False),
        ("baltimore_museum_of_art", "www.submarine.org", "Visit | Submarine", False),
        ("baltimore_museum_of_art", "www.other.org", "Visit | BMA", False),
        ("baltimore_museum_of_art", "bma.other.org", "Visit", False),
        ("com_center", "www.greermansion.com", "Visit", False),
        ("org_mansion", "www.greermansion.org", "Visit", False),
        ("baltimore_museum_of_art", "artbma.org", "Plan Your Visit", True),
        ("baltimore_museum_of_art", "www.bma.org", "Visit", True),
        ("baltimore_museum_of_art", "tickets.artbma.org", "Visit", True),
        ("greer_mansion", "www.greermansion.org", "Visit", True),
    ],
)
def test_initials_must_be_the_name_of_the_site(
    place: str, host: str, title: str, free: bool
) -> None:
    page = f"Admission is free.\nPage title: {title}"
    field = f"{place}_admission_fee"
    assert quoted_free(field, "Admission is free.", page, host) is free


@pytest.mark.parametrize(
    "more,free",
    [
        ("Handmade gifts from $5 in our gift shop.", True),
        ("Gifts from $5 at the museum shop.", True),
        ("Unique gifts and souvenirs from $5 are available in our gift shop.", True),
        ("Gift shop: handmade gifts from $5.", True),
        ("Handmade gifts from $5.", False),
        ("A gift of $5 at the gift shop.", False),
        ("Gifts of $5 are collected in our gift shop.", False),
        ("Handmade gifts from $5 in our gift shop, admission $5.", False),
        ("Handmade gifts and tickets from $5 in our gift shop.", False),
        ("Gifts from $5 in our gift shop let you in.", False),
        ("Visitors give gifts from $5 in our gift shop.", False),
    ],
)
def test_a_gift_for_sale_is_not_a_gift_owed(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"{_FAR_OFF}{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize(
    "more,free",
    [
        ("Allow a minimum of two hours for your visit.", True),
        ("Please allow a minimum of 90 minutes to see everything.", True),
        ("We recommend allowing a minimum of 2 to 3 hours for a visit.", True),
        ("Plan a minimum of one hour.", True),
        ("A minimum of two adults is needed.", False),
        ("A minimum donation applies.", False),
        ("The minimum age is 12.", False),
        ("Book a minimum of two hours ahead.", False),
        ("Allow a minimum of two hours for your visit and a minimum gift.", False),
        ("Allow a minimum of $5 for your visit.", False),
        ("Allow a minimum of two hours for your visit on Sundays.", False),
        ("A minimum of two hours' notice is required.", False),
    ],
)
def test_time_to_allow_is_no_obligation(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize(
    "more,free",
    [
        ("Parking is $5 payable at the machine.", True),
        ("Parking: $5, payable by card.", True),
        ("Parking is $5 payable on entry.", False),
        ("Parking and entry are $5 payable at the machine.", False),
        ("$5 is payable at the machine.", False),
        ("A $5 parking levy is payable at the machine.", False),
        ("Parking is $5 and mandatory, payable at the machine.", False),
        ("Admission is $5 payable at the machine.", False),
    ],
)
def test_parking_payable_somewhere_is_parking(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize(
    "more,free",
    [
        ("Open daily.", True),
        ("The museum is open daily.", True),
        ("Only on Sundays.", False),
        ("For members.", False),
        ("Adults $25.", False),
        ("Sundays only.", False),
        ("A ticket is required.", True),
        ("A fee applies on Sundays.", False),
        ("A $5 donation is required.", False),
    ],
)
def test_a_full_stop_ends_a_sentence_without_a_space(more: str, free: bool) -> None:
    field, host, title = _HOUSE
    for page in (f"Admission is free.{more}", f"Welcome.Admission is free.{more}Thank you."):
        page = f"{page}\nPage title: {title}"
        assert quoted_free(field, "Admission is free.", page, host) is free, page


@pytest.mark.parametrize(
    "more,free",
    [
        ("Parking for tour visitors: $5.", True),
        ("Parking for tour guests is $5.", True),
        ("Tour and parking: $5.", False),
        ("Parking and tour for visitors: $5.", False),
        ("Tour for visitors: $5.", False),
        ("Parking for tour visitors: $5, tour $10.", False),
        ("Parking with a tour: $5.", False),
    ],
)
def test_parking_for_a_tour_is_not_the_tour(more: str, free: bool) -> None:
    _, host, title = _HOUSE
    quote = "Tour tickets are free."
    page = f"{quote}\nPicnics.\nRoses.\nOaks.\nElms.\n{more}\nPage title: {title}"
    assert quoted_free("tour_ticket_price", quote, page, host) is free, page


_WHERE_TO_ASK = """For more information, contact us.|For directions, see our map.
For more information, please call 555-0100.|For questions, email us.|For details, visit our website.
For more information, visit www.greermansion.org.|For further details see the calendar.
For more information, contact info@greermansion.org."""
_NOT_JUST_WHERE = """For more information on Sundays, contact us.|For members, see our map.
For free entry, contact us.|For free tickets, visit our website.|For admission, call 555-0100.
For more information, contact us to pay.|For students.|For more.|For directions, pay us.
For more information, see our prices.|For discounts, visit our website.|For a visit, contact us."""


@pytest.mark.parametrize("more", re.split(r"[|\n]", _WHERE_TO_ASK))
def test_where_to_ask_is_no_condition(more: str) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host), page


@pytest.mark.parametrize("more", re.split(r"[|\n]", _NOT_JUST_WHERE))
def test_any_other_for_may_be_a_condition(more: str) -> None:
    field, host, title = _HOUSE
    page = f"Admission is free.\n{more}\nPage title: {title}"
    assert not quoted_free(field, "Admission is free.", page, host), page


_ABOUT_AN_EVENT = """Film Series at Greer Mansion | Greer Mansion
Film Series at Greer Mansion|Greer Mansion Film Series|Greer Mansion Film Series | Greer Mansion
Quilt Show at Greer Mansion|Egg Hunt at the Greer Mansion|Greer Mansion Summer Camp
Greer Mansion Egg Hunt | Greer Mansion|Jazz Night with Greer Mansion|Greer Mansion: Film Series
Visit | Film Series at Greer Mansion|Greer Mansion Concerts|Greer Mansion Holiday Market"""
_ABOUT_THE_PLACE = """Visit | Greer Mansion|Greer Mansion|Greer Mansion | Visit
Admission | Greer Mansion (U.S. National Park Service)|Plan Your Visit - The Greer Mansion
Hours & Admission | Greer Mansion of Philadelphia|Visit Greer Mansion | Greer Mansion"""


def _titles(block: str) -> list[str]:
    return re.split(r"\n|(?<! )\|(?! )", block)


@pytest.mark.parametrize("said", ["Admission is at no charge.", "Admission is free."])
@pytest.mark.parametrize("title", _titles(_ABOUT_AN_EVENT))
def test_an_event_named_with_its_venue_is_not_the_venue(title: str, said: str) -> None:
    field, host, _ = _HOUSE
    assert not quoted_free(field, said, f"{said}\nPage title: {title}", host), title


@pytest.mark.parametrize("title", _titles(_ABOUT_THE_PLACE))
def test_a_title_about_the_place_itself(title: str) -> None:
    field, host, _ = _HOUSE
    said = "Admission is at no charge."
    assert quoted_free(field, said, f"{said}\nPage title: {title}", host), title


@pytest.mark.parametrize(
    ("line", "free"),
    [
        ("There is no $5 admission charge.", True),
        ("There is no $5 entrance fee.", True),
        ("There is no $5 admission charge on Sundays.", False),
        ("There is no $5 admission charge for members.", False),
        ("There is no $5 admission charge; adults pay $10.", False),
        ("There is a $5 admission charge.", False),
        ("There is no $5 discount on admission.", False),
    ],
)
def test_an_amount_nobody_charges(line: str, free: bool) -> None:
    field, host, title = _HOUSE
    far = "The mansion was built in 1901.\n" * 4
    page = f"Admission is free.\n{far}{line}\nPage title: {title}"
    assert quoted_free(field, "Admission is free.", page, host) is free, line


@pytest.mark.parametrize("piece", ["a", "1 ", "film at ", "greer mansion | ", " at", "| "])
def test_a_long_title_is_read_in_bounded_time(piece: str) -> None:
    field, host, _ = _HOUSE
    page = f"Admission is free.\nPage title: Greer Mansion {piece * 20_000}"
    started = time.perf_counter()
    quoted_free(field, "Admission is free.", page, host)
    assert time.perf_counter() - started < 2


# --- P0: multi-part requests must prove every requested fact (the navigate-2 lesson) ---
# The owner ruled on 2026-12-26 that a partial answer does not count. These tests pin the
# deterministic coverage rule: a receipt is VERIFIED only when every field in the success
# predicate is confirmed; a requested fact the pages never proved yields PARTIAL and a
# "Not published" row, never VERIFIED.


def _navigate_predicate(*fields: str) -> Intent:
    return Intent(
        task_type="NAVIGATE", success_predicate=["destination_url", *fields], allowed_origins=[]
    )


MUSEUM_DOC = (
    "Museum of Wonder. Open daily 10 am - 5 pm.\n"
    "General admission: Adults $25, Children $12.\n"
    "Page address: https://museum.example/visit\nPage title: Visit | Museum of Wonder"
)
MUSEUM_SHA = "b" * 64


def test_multipoint_navigate_needs_every_requested_fact_for_verified() -> None:
    """heldout navigate-2: the question asked for hours AND ticket prices; the page given
    had prices but only that day's hours. Both facts must be confirmed, or PARTIAL."""
    intent = _navigate_predicate("museum_hours", "ticket_prices")
    dest = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="https://museum.example/visit",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    ev = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="General admission: Adults $25, Children $12.",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    verified = verify_claims(
        [
            claim("destination_url", "https://museum.example/visit", dest),
            claim("ticket_prices", "Adults $25, Children $12", ev),
        ],
        {dest.id: dest, ev.id: ev},
        {MUSEUM_SHA: MUSEUM_DOC},
        now=NOW,
    )
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "PARTIAL"  # hours never proven
    assert receipt.missing == [{"field": "museum_hours", "value": "Not published"}]
    assert {c.field for c in receipt.confirmed} == {"destination_url", "ticket_prices"}


def test_multipoint_navigate_verified_only_when_all_parts_proven() -> None:
    intent = _navigate_predicate("museum_hours", "ticket_prices")
    dest = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="https://museum.example/visit",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    hours = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="Open daily 10 am - 5 pm.",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    ev = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="General admission: Adults $25, Children $12.",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    verified = verify_claims(
        [
            claim("destination_url", "https://museum.example/visit", dest),
            claim("museum_hours", "10 am - 5 pm", hours),
            claim("ticket_prices", "Adults $25, Children $12", ev),
        ],
        {dest.id: dest, hours.id: hours, ev.id: ev},
        {MUSEUM_SHA: MUSEUM_DOC},
        now=NOW,
    )
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "VERIFIED"
    assert len(receipt.confirmed) == 3


def test_partial_when_destination_only_is_proven() -> None:
    """The shape of the live failure: destination proven, nothing else. Must never be
    VERIFIED when the objective asked for facts too."""
    intent = _navigate_predicate("museum_hours")
    dest = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="https://museum.example/visit",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    verified = verify_claims(
        [claim("destination_url", "https://museum.example/visit", dest)],
        {dest.id: dest},
        {MUSEUM_SHA: MUSEUM_DOC},
        now=NOW,
    )
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "PARTIAL"
    assert receipt.missing == [{"field": "museum_hours", "value": "Not published"}]


def test_misleading_quote_does_not_confirm_a_requested_fact() -> None:
    """A quote that is on the page but whose value is misleading (special-event hours
    proposed as the museum's daily hours) must not confirm the requested hours field."""
    intent = _navigate_predicate("museum_hours")
    doc = MUSEUM_DOC + "\nSpecial event Friday: open until 9 pm."
    dest = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="https://museum.example/visit",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    ev = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="Special event Friday: open until 9 pm.",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    verified = verify_claims(
        [claim("destination_url", "https://museum.example/visit", dest)]
        + [claim("museum_hours", "open until 9 pm", ev)],
        {dest.id: dest, ev.id: ev},
        {MUSEUM_SHA: doc},
        now=NOW,
    )
    receipt = build_receipt(intent, verified, None)
    # The occasion's hours are not the museum's hours: PARTIAL, the hours unconfirmed.
    # The receipt keeps the honest row — uncertain "hours of an occasion", not published
    # — because the page did speak about hours, only about the event's.
    assert receipt.status == "PARTIAL"
    assert "museum_hours" not in {c.field for c in receipt.confirmed}
    [(hours)] = [c for c in receipt.uncertain if c.field == "museum_hours"]
    assert hours.reason == "hours of an occasion, not the regular schedule"


def test_wrong_entity_facts_do_not_confirm_the_requested_field() -> None:
    """A claim that belongs to another institution never confirms this field, and a
    multi-part request stays PARTIAL."""
    intent = Intent(
        task_type="FIND",
        success_predicate=["walters_admission", "hours"],
        allowed_origins=["https://thewalters.org"],
    )
    foreign_doc = (
        "Elsewhere Museum. Admission is free. Open Tuesday to Sunday.\n"
        "Page address: https://elsewhere.example/visit\nPage title: Visit | Elsewhere Museum"
    )
    ev = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://elsewhere.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="Admission is free.",
        doc_sha256="c" * 64,
        source_quality="THIRD_PARTY",
    )
    verified = verify_claims(
        [claim("walters_admission", "free", ev)], {ev.id: ev}, {"c" * 64: foreign_doc}, now=NOW
    )
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "PARTIAL"
    assert receipt.missing[0]["field"] == "hours"


def test_contradictory_evidence_prevents_false_confirmation() -> None:
    """Two pages that disagree about a requested fact leave it unconfirmed: PARTIAL, and
    both claims listed as uncertain, never a picked winner marked VERIFIED."""
    intent = _navigate_predicate("ticket_prices")
    good = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="General admission: Adults $25, Children $12.",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    guide = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://guide.example/museums",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="Admission: $987",
        doc_sha256="d" * 64,
        source_quality="THIRD_PARTY",
    )
    verified = verify_claims(
        [
            claim("destination_url", "https://museum.example/visit", good),
            claim("ticket_prices", "Adults $25", good),
            claim("ticket_prices", "$987", guide),
        ],
        {good.id: good, guide.id: guide},
        {
            MUSEUM_SHA: MUSEUM_DOC,
            "d"
            * 64: "Guide to museums. Admission: $987\nPage address: https://guide.example/museums",
        },
        now=NOW,
    )
    receipt = build_receipt(intent, verified, None)
    # A contested predicate field confirms nothing: both prices go uncertain, the receipt
    # is PARTIAL, and no winner is picked silently — the strictest honest outcome.
    assert {c.field for c in receipt.confirmed} == set()
    uncertain_fields = {c.field for c in receipt.uncertain}
    assert {"ticket_prices", "destination_url"} <= uncertain_fields
    assert receipt.status == "PARTIAL"


def test_model_confidence_is_never_the_decider() -> None:
    """A claim whose value is not in its excerpt is unsupported no matter how plausible the
    value looks (deterministic proof, not model confidence)."""
    intent = _navigate_predicate("museum_hours")
    ev = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="General admission: Adults $25, Children $12.",
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    verified = verify_claims(
        [claim("museum_hours", "10 am - 5 pm", ev)],  # plausible but not in this excerpt
        {ev.id: ev},
        {MUSEUM_SHA: MUSEUM_DOC},
        now=NOW,
    )
    [v] = verified
    assert not v.supported and v.reason == "value not in excerpt"
    receipt = build_receipt(intent, verified, None)
    assert receipt.status == "PARTIAL"


# --- REV-MC F3: a day-first date on the PAGE must be collected, not just normalized ---


def test_day_first_page_date_supports_a_claim() -> None:
    """The document writes "15 March 2027" (day-first). The claim's value, in either
    order, must be provable from that page: _dates_in collects the page's date too, not
    only normalize() the model's."""
    doc = (
        "Registration closes 15 March 2027.\n"
        "Page address: https://camp.example/register\nPage title: Register | Camp"
    )
    ev = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://camp.example/register",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt="Registration closes 15 March 2027.",
        doc_sha256="e" * 64,
        source_quality="ORGANIZATION",
    )
    for value in ("15 March 2027", "March 15, 2027", "2027-03-15"):
        verified = verify_claims(
            [claim("deadline", value, ev)], {ev.id: ev}, {"e" * 64: doc}, now=NOW
        )
        [v] = verified
        assert v.supported, f"value {value!r} must be provable from the day-first page"


def test_day_first_dates_in_collects_both_orders() -> None:
    assert _dates_in("15 March 2027 and March 15, 2027") == {"2027-03-15"}


def test_a_price_is_not_read_as_a_day_first_date() -> None:
    """REV-MC N5: '$25 March 2027' is money before a month, not March the 25th."""
    assert _dates_in("$25 March 2027") == set()
    assert _dates_in("Adults $12 Sept 2026") == set()
    assert _dates_in("15 March 2027") == {"2027-03-15"}  # the guard must not overreach


# --- F6 closed: occasion hours vs the regular schedule (REV-MC round 3) ---


@pytest.mark.parametrize(
    ("excerpt", "occasion"),
    [
        ("Special event Friday: open until 9 pm.", True),
        ("Tonight only: open until 9 pm.", True),
        ("Holiday hours: 10 am - 7 pm.", True),
        ("Late nights every first Friday: open until 9 pm.", True),
        ("Summer hours: 9 am - 6 pm.", True),
        ("Extended-hours weekend: open until 10 pm.", True),
        # REV-MU2: an occasion phrased without a trailing hours-word (the festival
        # clause) still limits the times it states.
        ("During the festival, open until 10 pm.", True),
        ("Open until 10 pm for the fair.", True),
        # The schedule's own vocabulary: no occasion marker, must stay confirmed.
        ("Open daily 10 am - 5 pm.", False),
        ("Friday: 10 am - 9 pm.", False),
        ("Open weekends 9 am - 6 pm.", False),
        ("Today's hours: 10 am - 5 pm.", False),
    ],
)
def test_occasion_hours_never_stand_in_for_the_schedule(excerpt: str, occasion: bool) -> None:
    doc = f"Museum of Wonder.\n{excerpt}\nPage address: https://museum.example/visit"
    ev = EvidenceRecord(
        id=uuid.uuid4(),
        url="https://museum.example/visit",
        retrieved_at=NOW - timedelta(hours=1),
        excerpt=excerpt,
        doc_sha256=MUSEUM_SHA,
        source_quality="ORGANIZATION",
    )
    verified = verify_claims(
        [claim("museum_hours", excerpt, ev)], {ev.id: ev}, {MUSEUM_SHA: doc}, now=NOW
    )
    [v] = verified
    if occasion:
        assert not v.supported and v.reason == "hours of an occasion, not the regular schedule"
    else:
        assert v.supported, f"a regular schedule must stay confirmed: {excerpt!r}"
