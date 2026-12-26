"""Benchmark scoring (spec §10). Deterministic: a case is correct when the receipt
status matches and every expected confirmed field has the expected normalized
value and no confirmed claim contradicts one. A VERIFIED receipt that the case did not
expect, or that carries a wrong fact, is a false VERIFIED. No judge model."""

import asyncio
import re
import statistics
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from relay_worker.verification.free import AUDIENCE as _AUDIENCE
from relay_worker.verification.free import means_free
from relay_worker.verification.verifier import (
    NOT_IN_QUOTE,
    PLUS,
    Kind,
    kind_for,
    normalize,
    prices_in,
    same_fact_key,
    value_kind,
    without_ages,
)

DISCLAIMER = (
    "Fixture benchmark; the held-out public set (30/25/25/20) needs a live model and "
    "public pages, not authorized."
)


@dataclass(frozen=True)
class Outcome:
    correct: bool
    false_verified: bool
    reason: str
    status: str = ""
    # Confirmed receipt claims against the case's ground truth. Judged: the claim's name
    # points at exactly one expected fact. Unjudged: it points at none, or at several.
    claims_right: int = 0
    claims_judged: int = 0
    claims_unjudged: int = 0
    # Another page of the right site: right if it answers the question, which a person must read.
    to_check: bool = False


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").rstrip(".").removeprefix("www.")
    except ValueError:
        return ""


def same_site(url: str, other: str) -> bool:
    a, b = _host(url), _host(other)
    return bool(a and b) and (a == b or a.endswith(f".{b}") or b.endswith(f".{a}"))


def _destinations(
    expect: dict[str, Any], confirmed: dict[str, str]
) -> tuple[dict[str, str], list[str]]:
    """The owner's rule for "where do I ...": another page of the right site is not wrong for
    being another page. One a person found to answer counts as the expected page, one found not
    to stays wrong, and one nobody has read is taken out and returned as open."""
    facts: dict[str, str] = expect.get("confirmed", {})
    want = facts.get("destination_url")
    if want is None:
        return confirmed, []

    def key(url: str) -> str:
        return same_fact_key(url, "url").lower()  # as in _matches: /Visit is /visit

    checked = {key(p["url"]): p["answers"] for p in expect.get("checked", [])}
    named = _same_identity("destination_url", confirmed, facts)  # not a privacy_url beside it
    known, unread = dict(confirmed), []
    for name, value in confirmed.items():
        about = name in named or _fact_for(name, confirmed, facts) == "destination_url"
        if not about or value_kind(name, value) != "url" or not same_site(value, want):
            continue
        if _matches(value, want, "url", name):
            continue
        answers = checked.get(key(value))
        if answers:
            known[name] = want
        elif answers is None:
            del known[name]
            unread.append(value)
    return known, unread


def score(
    case: dict[str, Any], status: str, confirmed: dict[str, str], stop_code: str | None
) -> Outcome:
    known, unread = _destinations(case["expect"], confirmed)
    out = _score(case, status, known, stop_code)
    if not unread or out.false_verified:
        return out
    return replace(
        out,
        correct=False,
        reason=f"to check by hand: {', '.join(unread)} is on the right site",
        claims_unjudged=out.claims_unjudged + len(unread),
        to_check=True,
    )


def _score(
    case: dict[str, Any], status: str, confirmed: dict[str, str], stop_code: str | None
) -> Outcome:
    expect = case["expect"]
    # Live cases list the statuses that are right when the facts match (the model picks
    # the success predicate, so VERIFIED and PARTIAL are both honest outcomes).
    allowed = [expect["status"]] if isinstance(expect["status"], str) else list(expect["status"])
    false_verified = status == "VERIFIED" and "VERIFIED" not in allowed
    if status not in allowed:
        why = f"status {status} != {'|'.join(allowed)}"
        if stop_code:
            why += f"; code {stop_code}"
        return Outcome(False, false_verified, why, status)
    if "stop_code" in expect and stop_code != expect["stop_code"]:
        return Outcome(False, False, f"stop_code {stop_code} != {expect['stop_code']}", status)
    wrong: list[str] = []
    missing: list[str] = []
    facts: dict[str, str] = expect.get("confirmed", {})
    for field, want in facts.items():
        kind = _fact_kind(field, want)
        got = confirmed.get(field)
        # A live model names its own fields: a fact may sit under another name that
        # shares an identity word (adult_fee ~ adult_ticket_price), never under any name.
        near = {field: got} if got is not None else _same_identity(field, confirmed, facts)
        if kind == "phone":  # a number is its own proof: "toll_free_number" may well be the one
            near |= {
                k: v
                for k, v in confirmed.items()
                if k not in facts and _matches(v, want, kind, field) and not _other_line(k, field)
            }
        if kind == "text" and (due := _opening(want)) and due.days and not due.times:
            # "Which days is it open?" is answered by hours that name the days, when they are the
            # hours asked for: not a tour's or the restaurant's.
            near |= {
                k: v
                for f, hours in facts.items()
                if "hours" in _identity(f)
                for k, v in _same_identity(f, confirmed, facts).items()
                if _matches(v, hours, "text", f) and _matches(v, want, kind, field)
            }
        # A street address is often called the location. A vaguer one ("Center City") is no
        # answer and no contradiction.
        places = _places(field, confirmed, facts)
        elsewhere = [v for v in places if _street_line(v) and not _matches(v, want, kind, field)]
        if elsewhere:  # even next to the right one: the reader cannot tell which to believe
            wrong.append(f"{field}: {elsewhere[0]!r} != {want!r}")
            continue
        if any(_matches(v, want, kind, field) for v in [*near.values(), *places]):
            continue
        # Only a value of the same kind can be the wrong answer: an address does not
        # contradict a phone number. The value decides when the name does not say. Whatever
        # stands under the fact's own name is always the answer given for it.
        rivals = [
            v
            for k, v in near.items()
            if (k == field or _answers(k, v, field, want, kind)) and not _lacks_days(v, want, kind)
        ]
        if rivals:
            wrong.append(f"{field}: {rivals[0]!r} != {want!r}")
        else:
            missing.append(field)
    against = {
        name: fact
        for name, value in confirmed.items()
        if (fact := _fact_for(name, confirmed, facts))
        and not _lacks_days(value, facts[fact], _fact_kind(fact, facts[fact]))
    }
    bad = [
        n
        for n, f in against.items()
        if not _matches(confirmed[n], facts[f], _fact_kind(f, facts[f]), f)
    ]
    claims = (len(against) - len(bad), len(against), len(confirmed) - len(against))
    # A second value for a known fact fails the case even when the right one is there too: the
    # reader of the receipt cannot tell which to believe.
    reported = {w.split(":", 1)[0] for w in wrong}
    wrong += [
        f"{n}: {confirmed[n]!r} contradicts {against[n]} {facts[against[n]]!r}"
        for n in bad
        if against[n] not in reported
    ]
    if wrong:
        # A VERIFIED receipt with a contradicting fact is the worst outcome.
        return Outcome(
            False,
            status == "VERIFIED",
            "; ".join(wrong + [f"{m}: missing" for m in missing]),
            status,
            *claims,
        )
    if missing:
        return Outcome(False, False, "missing: " + ", ".join(missing), status, *claims)
    return Outcome(True, False, "ok", status, *claims)


_KIND_WORDS = frozenset("fee price cost url link phone date deadline period".split())
_NEGATION = re.compile(r"\b(not|no|never|closed|except)\b|n't")


# Makes a name about something else than the plain fact: a TTY line, a member price.
_QUALIFIERS = frozenset(
    "tty tdd fax text sms member military veteran resident nonresident senior student child youth "
    "infant teacher special exhibition exhibitions exhibit tour discount discounted group "
    "parking fourth grade access family".split()
)
# Other names for the same thing, and words that say nothing about whose fact it is.
_SYNONYMS = dict.fromkeys(
    "entry entrance admissions admittance ticket tickets".split(), "admission"
)
_VAGUE = frozenset(
    "admission general regular standard basic total visit visitor online onsite policy notes info "
    "of the and at in is museum".split()
)
_ENTRY_TERMS = re.compile(
    r"\bwith (?:an? )?(?:free )?(?:advance |timed[ -]?|entry )*(?:reservations?|tickets?)\b", re.I
)

# "Free, timed tickets required": how to get in, not what it costs.
_TICKET_NOTE = re.compile(
    r"(?<![\s,;(])[\s,;(]+(?:no )?(?:advance |timed[ -]?|entry )*(?:tickets?|reservations?)"
    r"(?: are| is)?(?: not)? (?:required|needed|necessary|recommended)[).]*$",
    re.I,
)
_NO_FEE = re.compile(
    r"(?:there (?:is|are) )?no (?:(?:admission|entrance|entry) )?(?:fees?|charges?|cost)"
    r"(?: (?:for (?:admission|entry)|to (?:enter|visit)))?\.?",
    re.I,
)
# A range, a limit or a discount is not the price it mentions.
_NOT_THE_PRICE = re.compile(
    r"\b(?:from|starting (?:at|from)|up to|at (?:least|most)|(?:more|less) than|over|not|save)\s+"
    rf"(?:us)?[$\u20ac\u00a3]?\s?\d|\d\s*(?:{PLUS}|(?:off|discount)\b)",
    re.I,
)


def _identity(field: str) -> set[str]:
    words = field.lower().replace("usa_gov", "usagov").split("_")
    return {_SYNONYMS.get(w, _AUDIENCE.get(w, w)) for w in words} - _KIND_WORDS


def _owner(name: str, names: Sequence[str], facts: dict[str, str], kind: Kind) -> str | None:
    """Which expected fact of this kind a name is about. A fact shared by two institutions is
    told apart by the words the others lack: "general_admission" is neither museum's. A name
    that fits none by its words ("baltimore_museum_of_art_admission" for "bma_admission") goes to
    the one fact nothing else answers."""
    peers = {f: _identity(f) for f, want in facts.items() if _fact_kind(f, want) == kind}
    if name in facts:
        return name
    ident = _identity(name)
    common = {w for ws in peers.values() for w in ws if sum(w in o for o in peers.values()) > 1}

    def told_apart(fact: str) -> bool:
        shared = ident & peers[fact]
        return bool(shared) and bool(shared - common - _VAGUE or peers[fact] <= ident)

    # A fact named in full comes before one that shares more words: usagov_contact_center_phone
    # is usagov_phone, not uscis_contact_center_phone.
    fits = {
        f: (ws <= ident, len(ident & ws), -len(ws - ident))
        for f, ws in peers.items()
        if told_apart(f)
    }
    if fits:
        best = [f for f, rank in fits.items() if rank == max(fits.values())]
        return best[0] if len(best) == 1 else None
    own_words = ident - {w for ws in peers.values() for w in ws} - _VAGUE - set(_AUDIENCE.values())
    if not own_words or not ident & common:
        return None
    answered = {_owner(n, (), facts, kind) for n in names if n != name}
    left = [f for f in peers if f not in answered]
    return left[0] if len(left) == 1 else None


def _places(field: str, confirmed: dict[str, str], facts: dict[str, str]) -> list[str]:
    """What the receipt gives as the location this address is about, by the same rules as any
    other name. One by one: a location and a venue can disagree."""
    if "address" not in _identity(field):
        return []
    return [
        value
        for name, value in confirmed.items()
        if {"location", "venue"} & _identity(name)
        and _same_identity(field, {re.sub("location|venue", "address", name.lower()): value}, facts)
    ]


def _other_line(name: str, fact: str) -> bool:
    return bool((_identity(name) - _identity(fact)) & {"tty", "tdd", "fax", "text", "sms"})


def _something_else(name: str, fact: str) -> bool:
    ident, other = _identity(name), _identity(fact)
    groups = set(_AUDIENCE.values())
    others_people = ident & groups and other & groups and not ident & other & groups
    return bool((ident - other) & _QUALIFIERS or others_people)


def _answers(name: str, value: str, field: str, want: str, kind: Kind) -> bool:
    """Would a reader take this claim as the answer to the expected fact?"""
    if normalize(want, "text") == "free":  # a price or a condition is, a remark is not
        return value_kind(name, value) == "money" or "free" in value.lower()
    return kind in (kind_for(name), value_kind(name, value)) and (
        kind_for(field) != "text" or kind_for(name) == "text" or value_kind(name, value) == kind
    )


def _same_identity(field: str, confirmed: dict[str, str], facts: dict[str, str]) -> dict[str, str]:
    ident, kind = _identity(field), _fact_kind(field, facts[field])
    names = list(confirmed)
    return {
        k: v
        for k, v in confirmed.items()
        if (_owner(k, names, facts, kind) == field if ident else k not in facts)
        and not _something_else(k, field)
    }


def _fact_kind(field: str, want: str) -> Kind:
    """An expected "free" is a price: $25 contradicts it, a sentence about tickets does not."""
    return "money" if normalize(want, "text") == "free" else value_kind(field, want)


def _fact_for(name: str, confirmed: dict[str, str], facts: dict[str, str]) -> str | None:
    """The one expected fact a confirmed claim is about, else None. Stricter than
    _same_identity, so another fact is not called wrong: same kind, and one name's identity
    words contain the other's (adult_ticket_price ~ adult_fee, not program_location ~
    program_name). Free text needs the same words: two sentences about admission can both be
    true, two prices cannot. The closest wins; a tie or a bare name (phone) is nobody's."""
    if name in facts:
        return name
    ident, value = _identity(name), confirmed[name]
    near: dict[tuple[bool, int], list[str]] = {}
    kind: Kind = "money" if means_free(name, value) else value_kind(name, value)
    for fact, want in facts.items():
        other = _identity(fact)
        shared = ident & other
        if _fact_kind(fact, want) != kind or not shared or _something_else(name, fact):
            continue
        if ident == other or (kind != "text" and shared in (ident, other)):
            near.setdefault((ident == other, len(shared)), []).append(fact)
    best = near[max(near)] if near else []
    owner = _owner(name, list(confirmed), facts, kind)
    if owner is not None and _something_else(name, owner):
        return None
    if kind != "text" or not best:  # prices and the like: whose it is decides
        return owner if kind != "text" else None
    return best[0] if len(best) == 1 else None


_STREET_TYPES = {
    "st": "street", "ave": "avenue", "av": "avenue", "pkwy": "parkway", "blvd": "boulevard",
    "rd": "road", "dr": "drive", "ln": "lane", "sq": "square", "pl": "place", "ct": "court",
    "way": "way", "plaza": "plaza", "circle": "circle", "terrace": "terrace",
}  # fmt: skip
_QUADRANTS = {"nw", "ne", "sw", "se"}
_COMPASS = {"n": "north", "s": "south", "e": "east", "w": "west"}


# Before a street address these make it a landmark: "2 blocks from 440 N. Broad Street".
_RELATIVE = frozenset(
    "block blocks mile miles minute minutes from near nearby across behind opposite next beside "
    "between around off formerly former previously".split()
)


_CROSS_AND_SUITE = re.compile(
    r"(?:\s+(?:at|and|&|@)\s+\d+(?:st|nd|rd|th)\b(?:\s+(?:street|st|avenue|ave)\b\.?)?)?"
    r"(?:,?\s*(?:(?:suite|ste\.?|floor|room|unit)\s*#?\w+|#\s*\w+|\d+(?:st|nd|rd|th)\s+floor\b))?",
    re.I,
)
_STATE_NAMES = {
    name.replace("_", " "): code
    for name, code in (
        pair.split(":")
        for pair in (
            "alabama:al alaska:ak arizona:az arkansas:ar california:ca colorado:co connecticut:ct "
            "delaware:de district_of_columbia:dc florida:fl georgia:ga hawaii:hi idaho:id "
            "illinois:il indiana:in iowa:ia kansas:ks kentucky:ky louisiana:la maine:me "
            "maryland:md massachusetts:ma michigan:mi minnesota:mn mississippi:ms missouri:mo "
            "montana:mt nebraska:ne nevada:nv new_hampshire:nh new_jersey:nj new_mexico:nm "
            "new_york:ny north_carolina:nc north_dakota:nd ohio:oh oklahoma:ok oregon:or "
            "pennsylvania:pa rhode_island:ri south_carolina:sc south_dakota:sd tennessee:tn "
            "texas:tx utah:ut vermont:vt virginia:va washington:wa west_virginia:wv wisconsin:wi "
            "wyoming:wy"
        ).split()
    )
}
_STATES = "|".join(_STATE_NAMES.values())
# A state after a city, spelled out or dotted: "Philadelphia, Pennsylvania 19106", "P.A.".
_STATE_NAME = re.compile(
    rf"(?<=[a-z])([\s,]\s*)(?:({'|'.join(_STATE_NAMES)})|([a-z])\.([a-z])\.)"
    r"(?=[\s.,]*(?:\d{5}(?:-\d{4})?)?[\s.,]*$)",
    re.I,
)


def _short_state(after_street: str) -> str:
    return _STATE_NAME.sub(
        lambda m: m[1] + (_STATE_NAMES[m[2].lower()] if m[2] else m[3] + m[4]), after_street
    )


# A city the expected address does not give: on its own only after a comma and written as a name,
# otherwise only with a state or ZIP.
_STATE_OR_ZIP = rf"(?:(?:,\s*|\s+)(?:{_STATES})\b(?:\s+\d{{5}})?|\s+\d{{5}})\b"
_ANY_CITY = re.compile(
    r"(?:,\s*[A-Z][a-z]+(?: [A-Z][a-z]+){0,2}"
    rf"|[\s,]\s*(?i:[a-z]+(?: [a-z]+){{0,2}}{_STATE_OR_ZIP})"
    r"(?:-\d{4})?)?[\s.,]*"
)


_COUNTRY = re.compile(r"(?:,\s*|\s+)(?:united states(?: of america)?|u\.?s\.?(?:a\.?)?)$", re.I)
# What may stand before an address: anything that ends in a comma, a colon or "at", or a name
# written as one ("School District of Philadelphia 440 N. Broad Street").
_NAME_BEFORE = re.compile(
    r"\D.*(?:[,:]|\b(?i:at))|[A-Z][A-Za-z'.]*(?: (?:[A-Z][A-Za-z'.]*|of|the|for|and|&))*"
)


def _split_address(text: str) -> tuple[tuple[str, ...], str, str]:
    """The street line, and what stands before and after it."""
    found = list(re.finditer(r"[a-z0-9]+", text.lower()))
    words = [_STREET_TYPES.get(w[0], _COMPASS.get(w[0], w[0])) for w in found]
    start = None
    for i, word in enumerate(words):
        if word.isdigit():
            start = i  # the last number before the street: "Building 1, 440 N. Broad Street"
        elif start is not None and i - start >= 2 and word in _STREET_TYPES.values():
            if i - start > 6 or _RELATIVE & set(words[:i]):
                break
            end = i + 1 if words[i + 1 : i + 2] and words[i + 1] in _QUADRANTS else i
            before, after = text[: found[start].start()], text[found[end].end() :]
            return tuple(words[start : end + 1]), before, after.removeprefix(".")
    return (), "", ""


def _street_line(text: str) -> tuple[str, ...]:
    """House number to street type ("440 north broad street"), or () without one. City and ZIP
    are left out: an address is as right without them."""
    return _split_address(text)[0]


def _same_address(got: str, want: str) -> bool:
    """The same street line in a text that is an address and nothing more: a name before it, a
    city, state and ZIP after it. Anything else may point to another place."""
    text = ", ".join(" ".join(line.split()) for line in got.splitlines() if line.strip())
    enclosed = re.fullmatch(r"([^()]*)\(([^()]*)\)\.?", text)
    if enclosed and _street_line(enclosed[2]):  # "The School District (440 N. Broad Street)"
        text = ", ".join(part.strip() for part in enclosed.groups() if part.strip())
    street, before, after = _split_address(_COUNTRY.sub("", text))
    due, _, due_after = _split_address(want)
    if street != due or _NEGATION.search(got.lower()):
        return False
    if before.strip() and not _NAME_BEFORE.fullmatch(before.strip()):
        return False
    if extra := _CROSS_AND_SUITE.match(after):
        after = after[extra.end() :]
    after, due_after = _short_state(after), _short_state(due_after)
    if not due_after:
        return _ANY_CITY.fullmatch(after) is not None
    # The expected city and state in any case and punctuation. The ZIP is not compared.
    known = set(re.findall(r"[a-z]+", due_after.lower()))
    rest = re.sub(r"\b\d{5}(?:-\d{4})?\b", " ", after.lower())
    if not any(len(word) == 2 for word in known):  # the expected address names no state
        rest = re.sub(r",\s*[a-z]{2}[\s.,]*$", " ", rest)
    return set(re.findall(r"[^\s.,]+", rest)) <= known


_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY = r"\b(mon|tue|wed|thu|fri|sat|sun)(?:s|rs|r|day|sday|nesday|rsday|urday)?s?\b\.?"
_TO = r"\s*(?:-|\bto\b|\bthrough\b|\bthru\b|\buntil\b|\btill?\b)\s*"
_CLOCK = r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s?m\b\.?"
_RANGE = rf"(\d{{1,2}}:\d\d[ap]m){_TO}(\d{{1,2}}:\d\d[ap]m|dark|dusk|sunset)"
_DAY_SPAN = rf"{_DAY}(?:{_TO}{_DAY})?"
_AND = r"(?:\s*(?:&|\band\b)\s*)"
# The days after "closed", up to a day that opening times follow: "closed Monday, Tuesday through
# Sunday 10 am - 5 pm" is closed on Monday only.
_CLOSED_DAY = rf"(?>{_DAY_SPAN})(?!\s*[:,]?\s*(?:from\s+)?\d)"
_HOLIDAY = (
    r"(?:new year['\u2019]?s(?: day| eve)?|thanksgiving(?: day)?|christmas(?: day| eve)?|"
    r"(?:memorial|labor|independence|veterans) day|easter(?: sunday)?|july 4(?:th)?|4th of july)"
)
_CLOSED = re.compile(
    rf"\bclosed(?: on)?\s+{_CLOSED_DAY}"
    rf"(?:(?:\s*,\s*(?:and\s+)?|{_AND})(?:{_CLOSED_DAY}|(?:major )?holidays|{_HOLIDAY}))*"
)
# When the last visitor may come in is not when it closes.
_LAST_ENTRY = re.compile(
    rf"\blast (?:entry|entrance|admission|tickets?)(?: is| are| sold| at)*[: ]+{_CLOCK}"
)
_FILLER = re.compile(
    r"\b(?:open|opening|hours|from|and|museum|library|gallery|zoo|garden|gardens|regular)\b"
)


class _Opening(NamedTuple):
    days: frozenset[str]
    times: frozenset[str]
    closed: frozenset[str] = frozenset()


def _days(text: str) -> frozenset[str]:
    days = set(_DAYS) if re.search(r"\bdaily\b|\bevery day\b", text) else set()
    for m in re.finditer(_DAY_SPAN, text):
        first = _DAYS.index(m[1])
        last = _DAYS.index(m[2]) if m[2] else first
        days |= {_DAYS[(first + i) % 7] for i in range((last - first) % 7 + 1)}
    return frozenset(days)


def _opening(text: str) -> _Opening | None:
    """The days and time ranges a text names, however it writes them; None when it says anything
    else. A name with a day in it is not opening hours, and words such as "not", "except" or
    "by appointment" change what the hours mean."""
    text = _LAST_ENTRY.sub(" ", normalize(text, "text"))
    text = re.sub(_CLOCK, lambda m: f"{int(m[1])}:{m[2] or '00'}{m[3]}m", text)
    closed = _days(" ; ".join(m[0] for m in _CLOSED.finditer(text)))
    text = _CLOSED.sub(" ", text)
    times = frozenset(f"{m[1]}-{m[2]}" for m in re.finditer(_RANGE, text))
    rest = re.sub(rf"{_RANGE}|{_DAY_SPAN}|\bdaily\b|\bevery day\b", " ", text)
    if re.search(r"[^\s,.:;()&-]", _FILLER.sub(" ", rest)):
        return None
    days = _days(text)
    return _Opening(days, times, closed) if days or times else None


def _clocks(text: str) -> set[tuple[int, str, str]]:
    """The different clock times in the text, last entry aside."""
    text = _LAST_ENTRY.sub(" ", normalize(text, "text"))
    return {(int(m[1]), m[2] or "00", m[3]) for m in re.finditer(_CLOCK, text)}


def _same_opening(said: _Opening, due: _Opening, field: str) -> bool:
    """One time range for every day named, on exactly the expected days, which the field name
    may give (wednesday_hours). A schedule with several ranges is not taken apart: which range
    holds on which day would be a guess."""
    named = _days(field.lower().replace("_", " "))
    if due.days:
        same_days = said.days == due.days
    else:
        same_days = not said.days or named <= said.days
    return (
        same_days
        and len(said.times) <= 1
        and (said.times == due.times or not due.times)
        and not said.closed & (due.days or named or said.days)
    )


def _lacks_days(got: str, want: str, kind: Kind) -> bool:
    """The right hours without the days they hold for: incomplete, but nothing false."""
    due = _opening(want) if kind == "text" else None
    said = _opening(got) if due is not None and due.days and due.times else None
    return (
        said is not None
        and due is not None
        and (not said.days and said.times == due.times and not said.closed & due.days)
    )


def _matches(got: str, want: str, kind: Kind, field: str) -> bool:
    if normalize(want, "text") == "free":  # so are "$0" and "Admission is free"
        got = _TICKET_NOTE.sub("", _ENTRY_TERMS.sub("", got)).strip()
        return means_free("admission", got) or _NO_FEE.fullmatch(got) is not None
    if kind == "text" and want[:1].isdigit() and _street_line(want):
        return _same_address(got, want)
    due = _opening(want) if kind == "text" else None
    if due and (said := _opening(got)):
        return _same_opening(said, due, field)
    if kind == "text" and due and due.times and len(_clocks(got)) > len(_clocks(want)):
        return False  # "Summer: 10 AM to 6 PM. Winter: 9:30 AM to 3 PM": which one holds?
    if kind == "phone":  # the expected numbers have no extension; the right one may add it
        return normalize(got, kind) == normalize(want, kind)
    g, w = same_fact_key(got, kind), same_fact_key(want, kind)
    if kind == "money":  # "$29 ($26 for members)" gives the price and an aside
        g = same_fact_key(got := re.sub(r"\([^)]*\)", "", got), kind)
    if kind == "money" and len(prices_in(got)) > 1:
        return False  # "$29 for members, $35 for others" is not the answer "$29"
    if kind == "money" and _NOT_THE_PRICE.search(without_ages(got)):
        return False
    if kind == "url":  # a site that tells /Visit from /visit does not use both for one page
        return g.lower() == w.lower()
    if not g or kind != "text" or g == w:
        return bool(g) and g == w
    # shortcut: a multi-word expected phrase inside un-negated model text counts; upgrade to
    # per-case accepted formulations once the live set shows real phrasings.
    return len(w.split()) > 1 and w in g and not _NEGATION.search(g)


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p * (len(ordered) - 1)))]


def pace_delay(
    calls: int, rpm: float | None, elapsed_s: float, tokens: int = 0, tpm: float | None = None
) -> float:
    """Seconds to wait after a case so its model calls average at most `rpm` a minute and its
    input tokens at most `tpm`. An average: one minute can hold up to two cases more."""
    need_s = max(calls * 60 / rpm if rpm else 0.0, tokens * 60 / tpm if tpm else 0.0)
    return max(0.0, need_s - elapsed_s)


class Ran(NamedTuple):
    """What one case spent, and the provider failures it met."""

    calls: int
    tokens: int
    failed: Sequence[str] = ()


# No later case can get past these: a rejected key, no credits, no such model, the day's quota
# gone, Tavily's plan used up (432, 433).
FATAL = re.compile(r"http (401|402|403|404|432|433)\b|per day$")
# The model answered, only not usefully: that is a result to score, not an outage.
MODEL_SIDE = ("finish ", "blocked ", "unparseable", "quote ", "claim ")
MAX_FAILING_CASES = 5  # in a row
COOLDOWN_S = 60.0  # both providers count their rate limits per minute


def stop_reason(failed: Sequence[str], failing_cases: int) -> str | None:
    """Why the run should start no more cases, or None. Going on would spend the quota that is
    left and score the outage as wrong answers."""
    if fatal := next((f for f in failed if FATAL.search(f)), None):
        return f"{fatal}: no later case can succeed"
    if failing_cases >= MAX_FAILING_CASES:
        return f"provider trouble in {failing_cases} cases in a row, last {failed[0]}"
    return None


async def drive(
    cases: list[dict[str, Any]],
    run_case: Callable[[dict[str, Any]], Awaitable[Ran]],
    on_case_done: Callable[[int, str | None], None],
    *,
    rpm: float | None = None,
    tpm: float | None = None,
    budget_s: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> tuple[int, str | None]:
    """Run the cases in order; return how many were not run and, if the run stopped early, why.
    The pacing wait falls between cases, so it never counts as task latency or eats a task's
    deadline; a case that met a per-minute limit is followed by a full minute. `on_case_done`
    gets the number of cases still to run and the stop reason after every case, and once more
    when the time is up, so a report exists however the run ends. No case starts once budget_s
    is spent."""
    start = clock()
    failing_cases = 0
    for i, case in enumerate(cases):
        if budget_s is not None and clock() - start >= budget_s:
            spent = f"the time budget of {budget_s / 60:g} minutes is spent"
            on_case_done(len(cases) - i, spent)
            return len(cases) - i, spent
        t0 = clock()
        ran = await run_case(case)
        left = len(cases) - i - 1
        outages = [f for f in ran.failed if not f.startswith(MODEL_SIDE)]
        failing_cases = failing_cases + 1 if outages else 0
        why = stop_reason(outages, failing_cases)
        on_case_done(left, why)
        if why:
            return left, why
        delay = pace_delay(ran.calls, rpm, clock() - t0, ran.tokens, tpm)
        if any("http 429" in f for f in outages):
            delay = max(delay, COOLDOWN_S)
        if left and delay:
            await sleep(delay)
    return 0, None


@dataclass(frozen=True)
class LivePlan:
    command: str | None  # None: these limits cannot finish a run
    warnings: list[str]


# Model requests of one full run, smoke included (docs/HANDOFF.md, "What one live run costs").
MIN_REQUESTS, MAX_REQUESTS = 102, 402
LIVE_MINUTES = 60  # --max-minutes in live.yml
MAX_PAGE_CHARS, FEW_PAGE_CHARS, MIN_PAGE_CHARS = 60_000, 20_000, 1_000


def live_plan(rpm_limit: int, tpm_limit: int, rpd_left: int) -> LivePlan:
    """The inputs of the one live run, from the project's limits. Pacing averages over a case,
    so it aims at two thirds of the requests and half the tokens; a page may take a quarter."""
    rpm, tpm, cap = min(30, rpm_limit * 2 // 3), tpm_limit // 2, min(MAX_PAGE_CHARS, tpm_limit // 4)
    no = []
    if rpd_left < MIN_REQUESTS:
        no.append(f"{rpd_left} requests left today, a run needs at least {MIN_REQUESTS}: wait for")
        no[-1] += " the reset at midnight Pacific"
    if rpm < 2:
        no.append(f"{rpm_limit} requests a minute are too few for a run")
    if cap < MIN_PAGE_CHARS:
        no.append(f"{tpm_limit} tokens a minute do not fit one page")
    if no:
        return LivePlan(None, no)
    warnings = []
    if rpd_left < MAX_REQUESTS:
        warnings.append(
            f"the quota may run out today: {rpd_left} requests left, a run can need {MAX_REQUESTS}"
        )
    if MAX_REQUESTS / rpm > LIVE_MINUTES:
        warnings.append(
            f"at {rpm} requests a minute a worst-case run passes {LIVE_MINUTES} minutes and ends "
            "INCOMPLETE"
        )
    if cap < FEW_PAGE_CHARS:
        warnings.append(f"pages are cut to {cap} characters, which can cost facts")
    inputs = f"-f rpm={rpm} -f tpm={tpm} -f max_page_chars={cap}"
    return LivePlan(f"gh workflow run live.yml --ref main {inputs}", warnings)


def explain(
    asked: Sequence[str],
    confirmed: Sequence[Mapping[str, Any]],
    uncertain: Sequence[Mapping[str, Any]],
    read: Sequence[str],
    quotes: Mapping[str, str] = MappingProxyType({}),
) -> str:
    """Why a live case failed, for the report: without it the only way to find out is another
    live run. Public pages only; a value may be page text, so it is cut and kept on one line."""

    def said(claims: Sequence[Mapping[str, Any]], default: str | None = None) -> str:
        shown = []
        for c in claims:
            where = [urlsplit(c.get("url") or "").hostname or "no source"]
            doubt = c.get("reason") or default
            value = " ".join(str(c["value"]).split())[:80]
            quote = quotes.get(str(c.get("evidence_id")), "") if doubt == NOT_IN_QUOTE else ""
            said_there = [f"quoted {' '.join(quote.split())[:200]!r}"] if quote else []
            note = ": ".join([*where, *([doubt] if doubt else []), *said_there])
            shown.append(f"{c['field']}={value!r} ({note})")
        return ", ".join(shown) or "nothing"

    parts = [f"asked {', '.join(asked) or 'nothing'}", f"confirmed {said(confirmed)}"]
    if uncertain:
        parts.append(f"unconfirmed {said(uncertain, 'sources disagree')}")
    return "; ".join([*parts, f"read {', '.join(read) or 'nothing'}"])


def _claim_correctness(total: list[Outcome]) -> str:
    right, judged = sum(o.claims_right for o in total), sum(o.claims_judged for o in total)
    if not judged:
        return "claim correctness: not measured (0 judged claims)"
    return (
        f"claim correctness: {right}/{judged} judged claims ({100 * right / judged:.0f} %, target "
        f"95 %); {sum(o.claims_unjudged for o in total)} confirmed claims matched no single known "
        "fact"
    )


def summarize(
    by_type: dict[str, list[Outcome]],
    latencies_s: list[float],
    cost_cents: int,
    *,
    providers: str = "mock model, fixture search",
    target: dict[str, int] | None = None,
    note: str = DISCLAIMER,
    not_run: int = 0,
    failures: Counter[str] | None = None,
    touched: int = 0,
    input_tokens: Sequence[int] = (),
    cut_pages: Sequence[int] = (),
    stopped: str | None = None,
    unread: Counter[str] | None = None,
    unread_in: int = 0,
    case_lines: Sequence[str] = (),
) -> str:
    lines = []
    ran = sum(len(outs) for outs in by_type.values())
    if not_run or stopped:
        lines += [
            f"INCOMPLETE: {not_run} of {ran + not_run} cases not run; no gate can be read from "
            "this report",
            *([f"stopped early: {stopped}"] if stopped else []),
            "",
        ]
    lines += ["| type | n | correct | incorrect | false VERIFIED |", "|---|---|---|---|---|"]
    total = [o for outs in by_type.values() for o in outs]
    for name, outs in [*sorted(by_type.items()), ("total", total)]:
        ok = sum(o.correct for o in outs)
        fv = sum(o.false_verified for o in outs)
        lines.append(f"| {name} | {len(outs)} | {ok} | {len(outs) - ok} | {fv} |")
    lines += [
        "",
        f"false VERIFIED: {sum(o.false_verified for o in total)} (gate: 0)",
        f"latency p50 {statistics.median(latencies_s) if latencies_s else 0:.2f} s, "
        f"p95 {_pct(latencies_s, 0.95):.2f} s over {len(latencies_s)} runs",
        f"cost reserved: {cost_cents} cents ({providers})",
    ]
    if waiting := sum(o.to_check for o in total):
        lines.append(
            f"to check by hand: {waiting} destination{'s' if waiting > 1 else ''} on the right "
            "site but not the expected page, counted as neither correct nor false; no gate can be "
            "read before someone has read them (benchmark/README.md)"
        )
    if statuses := Counter(o.status for o in total if o.status):
        lines.append("statuses: " + ", ".join(f"{k} {v}" for k, v in sorted(statuses.items())))
    if failures:
        reasons = ", ".join(f"{k} {v}" for k, v in failures.most_common())
        lines.append(f"provider failures: {reasons} (in {touched} of {ran} cases)")
    if unread:
        why = ", ".join(f"{k} {v}" for k, v in unread.most_common())
        lines.append(
            f"pages not read: {why} (in {unread_in} of {ran} cases); a fact missing in such a "
            "case may be the site's doing, not the model's"
        )
    if any(input_tokens):
        lines.append(
            f"model input tokens: {sum(input_tokens):,}, most in one case {max(input_tokens):,} "
            "(as reported by the provider; estimated for calls without a count)"
        )
    if any(cut_pages):
        hit = sum(1 for n in cut_pages if n)
        lines.append(f"pages cut to fit the model: {sum(cut_pages)} (in {hit} of {ran} cases)")
    if target:
        lines.append(_claim_correctness(total))
        per_type = ", ".join(f"{t} {len(by_type.get(t, []))}/{n}" for t, n in target.items())
        lines.append(f"set: {len(total)} of {sum(target.values())} target cases ({per_type})")
    lines += ["", note]
    if case_lines:  # indented: a code block, whatever a value contains
        lines += ["", "## Cases", "", *(f"    {' '.join(line.split())}" for line in case_lines)]
    return "\n".join(lines) + "\n"


def check_inventory(entries: list[dict[str, str]], repo: Path) -> list[str]:
    """Adversarial entries whose pytest node id names no live test function in that file;
    a skipped or xfail-marked function does not count as cover."""
    missing = []
    for e in entries:
        path, _, name = e["test"].partition("::")
        file = repo / path
        found = (
            re.search(
                rf"((?:^\s*@.*\n)*)^(async )?def {re.escape(name)}\(",
                file.read_text(encoding="utf-8"),
                re.M,
            )
            if file.is_file()
            else None
        )
        if found is None or re.search(r"mark\.(skip|xfail)", found.group(1)):
            missing.append(f"{e['id']}: {e['test']}")
    return missing
