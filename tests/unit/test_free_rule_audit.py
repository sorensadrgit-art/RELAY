"""Free-admission misclassification audit (MC-P2-1).

The owner's standing rule (2026-12-26): "free" is judged by word rules only, no
second model call. free.py's means_free/quoted_free/says_free is an allowlist, so the
sin is a false confirmation, not a missed one: an unconfirmed answer costs one answer,
a wrong one is a false VERIFIED.

This file pins the boundary in both directions. Every wording the brief names as a
misclassification risk (free trials, memberships, limited-day offers, unrelated free
services, "free with purchase", "free for groups", Spanish) must stay UNCONFIRMED,
and the plain wordings of "free" the HANDOFF names as missed are confirmed.

Hermes owns tests/unit/test_verifier.py; this file adds to it and changes nothing in it.
"""

import pytest

from relay_worker.verification.free import quoted_free

_PARK = "Fees & Passes - {} (U.S. National Park Service)"
_VAFO = (
    "valley_forge_national_historical_park_entrance_fee",
    "www.nps.gov",
    _PARK.format("Valley Forge National Historical Park"),
)
_WALTERS = ("walters_art_museum_admission_fee", "thewalters.org", "Visit | The Walters Art Museum")
_MEMBER = ("museum_membership_fee", "museum.example", "Membership | Museum")
_TOUR = ("penn_museum_tour_fee", "penn.museum", "Tours | Penn Museum")


def _page(where: tuple[str, str, str], quote: str) -> tuple[str, str, str]:
    field, host, title = where
    return field, f"{quote}\nPage title: {title}", host


@pytest.mark.parametrize(
    "where,quote",
    [
        # A trial is not admission: the word "free" belongs to the offer.
        (_VAFO, "Free trial of our museum membership."),
        (_VAFO, "Try our museum free for 30 days."),
        (_VAFO, "Free for your first 30 days."),
        # A membership is not admission.
        (_VAFO, "Free membership for one year."),
        (_VAFO, "Become a member free of charge."),
        (_VAFO, "Join free and get a free t-shirt."),
        # A limited day is not every day.
        (_VAFO, "Free admission on Sundays."),
        (_VAFO, "Free for a limited time."),
        (_VAFO, "Free this weekend only."),
        (_VAFO, "Free admission during the festival."),
        # Free things that are not the way in.
        (_VAFO, "Free Wi-Fi throughout the park."),
        (_VAFO, "Free parking at the park."),
        (_VAFO, "Free shipping on all orders."),
        (_VAFO, "Free cancellation up to 24 hours before."),
        (_VAFO, "Free guided tours every day."),
        (_VAFO, "Free shuttle bus to the park."),
        (_VAFO, "Free ranger programs."),
        # Free only with a purchase.
        (_VAFO, "Free gift with any purchase."),
        (_VAFO, "Free map with your ticket."),
        # Free only for groups.
        (_VAFO, "Free for groups of ten or more."),
        (_VAFO, "Free for school groups."),
        # Spanish is not covered (owner, 2026-12-26): it must stay unconfirmed.
        (_VAFO, "Entrada gratis."),
        (_VAFO, "La visita es gratuita."),
        (_VAFO, "El museo es gratis."),
        (_VAFO, "La entrada es gratuita."),
        # Wordings the HANDOFF names as still not accepted.
        (_VAFO, "Admission is free at most park sites."),
        (_VAFO, "Included with your ticket."),
    ],
)
def test_a_free_that_is_not_free_admission_confirms_nothing(
    where: tuple[str, str, str], quote: str
) -> None:
    """The sin is a false confirmation. Every one of these stays unconfirmed."""
    field, page, host = _page(where, quote)
    assert not quoted_free(field, quote, page, host)


@pytest.mark.parametrize(
    "where,quote",
    [
        (_VAFO, "An entrance pass is not required."),
        (_VAFO, "Entrance passes are not required."),
        (_VAFO, "An entrance pass is not needed."),
        (_WALTERS, "An entrance pass is not required."),
    ],
)
def test_an_entrance_pass_that_is_not_required_is_free_entrance(
    where: tuple[str, str, str], quote: str
) -> None:
    """A pass nobody needs to get in: the admission is free (HANDOFF, "Free", reworked)."""
    field, page, host = _page(where, quote)
    assert quoted_free(field, quote, page, host)


@pytest.mark.parametrize(
    "where,quote",
    [
        (_VAFO, "An entrance pass is required."),
        (_VAFO, "An entrance pass is not required on Sundays."),
        (_VAFO, "An entrance pass is not required for members."),
        (_VAFO, "An entrance pass is not required for the special exhibit."),
        (_VAFO, "An entrance pass is not required.\nAdmission: $15."),
        (_MEMBER, "An entrance pass is not required."),
        (_TOUR, "An entrance pass is not required."),
    ],
)
def test_a_pass_that_is_required_or_limited_is_not_free(
    where: tuple[str, str, str], quote: str
) -> None:
    """The new wording takes the same limits as every other way of saying "free"."""
    field, page, host = _page(where, quote)
    assert not quoted_free(field, quote, page, host)
