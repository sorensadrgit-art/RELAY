"""Does an excerpt say that the fee a field names is free? (owner decision, 2026-12-25)

"Free" counts as a price of zero only when the text ties it to that same fee: "Admission:
Free", "tickets are free", "children under 5 free" for a children's fee. Something else being
free (shipping, a trial, cancellation, parking, wifi) never counts. This is a list of accepted
sentence shapes, not a parser: anything it does not recognise stays unconfirmed, because a
missed "free" costs one answer and a wrong one is a false VERIFIED."""

import re

FREE_VALUE = re.compile(
    r"(?:(?:admission|entry|entrance) )?free(?: (?:admission|entry|entrance|of charge))?"
)
_ADMISSION = frozenset("admission admissions admittance entry entrance ticket tickets".split())
_EXTRAS = re.compile(
    r"\b(?:shipping|delivery|trials?|cancel\w*|refunds?|returns?|parking|wi-?fi|internet|shuttles?)\b"
)
_AUDIENCE = {
    word: group
    for group, words in {
        "adult": "adult adults",
        "child": "child children kid kids under younger",
        "infant": "infant infants baby babies toddler toddlers",
        "youth": "youth youths teen teens",
        "senior": "senior seniors",
        "student": "student students",
        "member": "member members holder holders cardholder cardholders",
        "military": "military veteran veterans",
        "teacher": "teacher teachers educator educators",
        "resident": "resident residents",
    }.items()
    for word in words.split()
}
# Words in a field name that do not say which fee it is.
_NEUTRAL = frozenset(
    "fee fees price prices cost costs general regular standard base total amount "
    "museum park visit visitor visitors online onsite".split()
)
_BE = frozenset("is are was were be remains".split())
_ADVERB = frozenset("always completely absolutely totally entirely also".split())
_EVERYONE = frozenset("all everyone everybody visitors guests public".split())
_NEGATED = re.compile(
    r"(?:\b(?:not|never|cannot|no longer)|n['\u2019]t)(?:\s+[\w'\u2019-]+){0,3}\s+free(?![\w-])"
)
# A sentence, clause, line or table cell; not the dot or comma inside a number, nor a comma
# before the condition it belongs to ("free, except on weekends").
_CONDITION = r"\s+(?:for|on|with|when|if|except|until|only|during|after|before)\b"
_CLAUSE = re.compile(rf"[;!?\n|]|\.(?!\d)|,(?!\d|{_CONDITION})|\b(?:but|while|although|plus)\b")


def quoted_free(field: str, excerpt: str, document: str) -> bool:
    """The excerpt says it, and still does with the rest of its statement on the page: the
    model picks the quote, and "Admission is free" may continue "for members", even on the
    next line."""
    if not says_free(field, excerpt):
        return False
    at = document.find(excerpt)
    while at >= 0:
        if says_free(field, _statement(document, at, at + len(excerpt))):
            return True
        at = document.find(excerpt, at + 1)
    return False


# A line that continues the statement above it instead of starting a new one.
_CONTINUES = re.compile(
    r"\s*(?:\(|(?:for|on|with|when|if|except|until|only|during|after|before)\b)", re.IGNORECASE
)


def _statement(document: str, start: int, end: int) -> str:
    """The lines the quote sits on, plus the lines that continue its condition: a qualifier
    on the next line ("Admission is free\\nfor members only") still limits the free statement.
    A continuation joins with a space so it stays in the same clause; any other line keeps
    its newline and stays a clause of its own."""
    start = document.rfind("\n", 0, start) + 1
    stop = document.find("\n", end)
    stop = len(document) if stop < 0 else stop
    text = document[start:stop]
    while stop < len(document):
        nxt = document.find("\n", stop + 1)
        line_end = len(document) if nxt < 0 else nxt
        line = document[stop + 1 : line_end]
        if not _CONTINUES.match(line):
            break
        text += " " + line
        stop = line_end
    return text


def says_free(field: str, excerpt: str) -> bool:
    text = excerpt.lower()
    if _NEGATED.search(text):
        return False
    words = set(field.lower().split("_"))
    audience = {_AUDIENCE[w] for w in words if w in _AUDIENCE}
    named = words - _AUDIENCE.keys() - _NEUTRAL
    if _EXTRAS.search(" ".join(words)):
        return False
    # certificate_fee is only free when the certificate is; adult_fee when admission is.
    admission = not named or bool(named & _ADMISSION)
    items = set(_ADMISSION) if admission else named
    if admission:
        items |= {w for w, group in _AUDIENCE.items() if group in audience}
    # "Admission\nFree" is one statement: a label and its cell or line.
    text = re.sub(r"\s*[\n|][\s|]*(?=free(?![\w-]))", " ", text)
    return any(
        _clause_says_free(clause, items, audience, admission) for clause in _CLAUSE.split(text)
    )


def _clause_says_free(clause: str, items: set[str], audience: set[str], admission: bool) -> bool:
    if _EXTRAS.search(clause):
        return False
    tokens = [re.sub(r"['\u2019]s?$", "", t) for t in re.findall(r"[\w$€£'\u2019-]+", clause)]
    tokens = [t for t in tokens if re.search(r"\w", t)]
    if not _for_audience(tokens, audience):
        return False
    for i, word in enumerate(tokens):
        if word != "free":
            continue
        before, after = tokens[:i], tokens[i + 1 :]
        if after[:2] == ["of", "charge"]:
            after = after[2:]
        noun = after[1:] if after[:1] == ["general"] else after
        if noun[:1] and noun[0] in items:  # free admission
            tied, after = True, noun[1:]
        elif admission and after[:1] == ["to"] and after[1:2] in (["visit"], ["enter"], ["attend"]):
            tied = True
        else:  # admission is free
            tied = _is_subject(before, items, audience)
        if tied and _unconditional(after, audience):
            return True
    return False


def _for_audience(tokens: list[str], audience: set[str]) -> bool:
    """False when the words name only other people: free for members is not free for adults."""
    named = {_AUDIENCE[t] for t in tokens if t in _AUDIENCE}
    return not named or bool(named & audience)


def _is_subject(before: list[str], items: set[str], audience: set[str]) -> bool:
    while before and before[-1] in _BE | _ADVERB:
        before = before[:-1]
    at = max((i for i, t in enumerate(before) if t in items), default=None)
    if at is None:
        return False
    between = before[at + 1 :]
    if any(t[0] in "$€£" or t in _BE for t in between) or not _for_audience(between, audience):
        return False
    links = {"to", "at", "for", "of", "fee", "fees", "price", "prices", "cost", "ages", "under"}
    return not between or between[0] in links or before[at] in {"under", "younger"}


# Words that join or qualify the audience itself ("for children under 5", "for all ages").
_AUDIENCE_LINKS = frozenset(
    "and or the all of a an aged age ages under over up to years old only".split()
)


def _unconditional(after: list[str], audience: set[str]) -> bool:
    """Every word after "free" must belong to an unrestricted statement: a suffix that goes
    on to name a time, a payment or another eligibility ("for all visitors on Sundays",
    "to visit with a paid pass") leaves the general price unconfirmed."""
    if not after:
        return True
    first, rest = after[0], after[1:]
    if first == "for":
        allowed = _EVERYONE | _AUDIENCE.keys() | _AUDIENCE_LINKS
        return (
            bool(rest)
            and all(t in allowed or t.isdigit() for t in rest)
            and any(t in _EVERYONE or _AUDIENCE.get(t) in audience for t in rest)
        )
    if first == "to":
        if rest[:1] and rest[0] in {"visit", "enter", "attend"}:
            return _unconditional(rest[1:], audience)
        return (
            bool(rest)
            and all(t in _EVERYONE or t in {"the", "our"} for t in rest)
            and any(t in _EVERYONE for t in rest)
        )
    if first in {"every", "all"}:
        return rest in (["day"], ["year"], ["year", "round"], ["day", "of", "the", "year"])
    if first in {"and", "daily", "always", "year-round"}:
        return _unconditional(rest, audience)
    return False
