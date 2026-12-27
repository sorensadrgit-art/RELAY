"""Deterministic verification. A claim is *supported* when its normalized value
appears in the evidence excerpt and the excerpt appears verbatim in the fetched
document (provenance, not entailment). The receipt reports supported claims as
"supported by source text", never as proven. Receipts never use the word
"Registered": RELAY reads, it does not act."""

import json
import re
from collections.abc import Collection, Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, NamedTuple
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from relay_worker.pages import PLAIN, TRACKING, page_rank
from relay_worker.providers.model import Intent, origin_host
from relay_worker.verification.free import (
    FREE_EXTRA,
    FREE_VALUE,
    means_free,
    names_in,
    page_title,
    quoted_free,
)

SourceQuality = Literal["OFFICIAL", "ORGANIZATION", "THIRD_PARTY"]
Kind = Literal["text", "date", "money", "url", "phone"]
MAX_EVIDENCE_AGE = timedelta(hours=24)
NOT_PUBLISHED = "Not published"
OTHER_INSTITUTION = "page is about another institution"
OUTRANKED = "the official page says otherwise"
NOT_OWN_SITE = "not on the organization's own site"
NOT_IN_QUOTE = "value not in excerpt"
NOT_CURRENT = "only an old, news or group page says this"
MORE_CURRENT = "a more current page differs"
ALTERNATIVE = "another page may answer this too"
_REGISTRY = json.loads((Path(__file__).parent / "official_hosts.json").read_text(encoding="utf-8"))
_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for m in names
}


def kind_for(field: str) -> Kind:
    name = field.lower()
    if any(k in name for k in ("date", "period", "deadline")):
        return "date"
    if any(k in name for k in ("fee", "price", "cost")):
        return "money"
    if any(k in name for k in ("url", "link")):
        return "url"
    if "phone" in name:
        return "phone"
    return "text"


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str
    value: str
    evidence_id: UUID
    kind: Kind = "text"

    @model_validator(mode="before")
    @classmethod
    def _default_kind(cls, data: object) -> object:
        if isinstance(data, dict) and "kind" not in data and isinstance(data.get("field"), str):
            return {**data, "kind": kind_for(data["field"])}
        return data


class EvidenceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    url: str
    retrieved_at: datetime
    excerpt: str = Field(max_length=500)
    doc_sha256: str = Field(min_length=64, max_length=64)
    source_quality: SourceQuality


class VerifiedClaim(BaseModel):
    claim: Claim
    supported: bool
    reason: str
    evidence: EvidenceRecord | None = None


class ReceiptClaim(Claim):
    """A claim as shown on the receipt: its value plus where and when it was read."""

    url: str | None = None
    retrieved_at: datetime | None = None
    reason: str | None = None  # why the claim is uncertain; None when confirmed


def _receipt_claim(v: VerifiedClaim, doubt: str | None = None) -> ReceiptClaim:
    """doubt: why a claim its page supports is still not confirmed."""
    ev = v.evidence
    return ReceiptClaim(
        **v.claim.model_dump(),
        url=ev.url if ev else None,
        retrieved_at=ev.retrieved_at if ev else None,
        reason=doubt if v.supported else v.reason,
    )


class Receipt(BaseModel):
    status: Literal["VERIFIED", "PARTIAL", "BLOCKED"]
    confirmed: list[ReceiptClaim]
    uncertain: list[ReceiptClaim]
    missing: list[dict[str, str]]
    next_action: dict[str, str] | None
    blocked_code: str | None = None


def _national(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return digits[1:] if len(digits) == 11 and digits[0] == "1" else digits


def normalize(value: str, kind: Kind) -> str:
    text = re.sub(r"\s+", " ", value).strip().lower().replace("–", "-").replace("—", "-")
    if kind == "date":
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text):
            return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}"
        if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text):
            return f"{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}"
        if m := re.fullmatch(r"([a-z]+)\.? (\d{1,2}),? (\d{4})", text):
            if month := _MONTHS.get(m[1]):
                return f"{m[3]}-{month:02d}-{int(m[2]):02d}"
        # Day-first spelled dates, with or without the period: 15 March 2027, 3 Sept 2026.
        # A spelled month cannot be a day-of-month written as a word, so there is no
        # month/day ambiguity to guard against here (the numeric forms stay US-order).
        if m := re.fullmatch(r"(\d{1,2}) ([a-z]+)\.?,? (\d{4})", text):
            if month := _MONTHS.get(m[2]):
                return f"{m[3]}-{month:02d}-{int(m[1]):02d}"
        return text
    if kind == "money":
        # "Adults 18-64: $29" is $29: the first number that is not an age.
        if m := re.search(_NUMBER, without_ages(text)):
            return f"{float(m[0].replace(',', '')):.2f}"
        return "0.00" if FREE_VALUE.fullmatch(text.rstrip(".!")) else text  # free is a price of 0
    if kind == "url":
        try:
            parts = urlsplit(value.strip())
            path = parts.path.rstrip("/")
            return f"{parts.scheme.lower()}://{(parts.netloc or '').lower()}{path}" + (
                f"?{parts.query}" if parts.query else ""
            )
        except ValueError:
            return value.strip().lower()
    if kind == "phone":
        text = _dialled(value)
        phones = _PHONE_RE.findall(text)  # "717-412-5300 ext. 5" is that number
        # Given twice, in digits and spelled, or with and without the 1, it is one number.
        numbers = {_national(p) for p in phones or [text]}
        return numbers.pop() if len(numbers) == 1 else _national(text)
    return text


def same_fact_key(value: str, kind: Kind) -> str:
    """For asking whether two claims agree. One page is often reached with and without https,
    www or a tracking tag; those are not two answers. Never used to check a claim against its
    excerpt, where the address must be the one the page carries."""
    key = normalize(value, kind)
    if kind == "phone":  # another extension is another answer
        return " x".join([key, *_EXTENSION.findall(_PHONE_RE.sub(" ", _dialled(value)))])
    if kind != "url":
        return key
    scheme, sep, rest = key.partition("://")
    if not sep or scheme not in {"http", "https"}:
        return key
    rest, _, query = rest.partition("?")
    host, slash, path = rest.partition("/")
    host = host.removesuffix(":443" if scheme == "https" else ":80").removeprefix("www.")
    kept = "&".join(p for p in query.split("&") if p and not TRACKING.match(p))
    return f"{host}{slash}{path}" + (f"?{kept}" if kept else "")


_DATE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"
    r"|\d{1,2}/\d{1,2}/\d{4}"
    r"|[A-Za-z]+\.? \d{1,2},? \d{4}"
    # Day-first, but the day number must not be a price or part of a longer number:
    # "$25 March 2027" is money followed by a month, not March the 25th (REV-MC N5).
    r"|(?<![$€£\d])\d{1,2} [A-Za-z]+\.?,? \d{4}"
)


def _dates_in(text: str) -> set[str]:
    return {normalize(m[0], "date") for m in _DATE.finditer(text)}


_GAP = r"(?:\s?[.\-\u2010-\u2013]\s?|\s)?"
_EXTENSION = re.compile(
    r"(?:\b(?:ext|extension|option|opt|press)\b|\bx(?=\s?\d)|#)[.:]?\s*#?(\d+)", re.IGNORECASE
)
# Another country's calling code is part of the number: +91 717-412-5300 is not a US phone.
_CODE = rf"(?:\+?1{_GAP}|(?:\+|011{_GAP})\d{{1,3}}{_GAP})"
_PHONE_RE = re.compile(rf"(?<!\d){_CODE}?\(?\d{{3}}\)?{_GAP}\d{{3}}{_GAP}\d{{4}}(?!\d)")

_SPELLED = re.compile(
    r"(?<![\w-])((?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?)([A-Z\d]{3}[.-]?[A-Z\d]{4})(?!\w)"
)
_KEYPAD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "22233344455566677778889999")


def _dialled(text: str) -> str:
    """A number spelled in letters, in digits: 1-855-411-CFPB is 1-855-411-2372."""
    return _SPELLED.sub(lambda m: m[1] + m[2].translate(_KEYPAD), text)


_PRICED_NAME = re.compile(
    r"(?:^|_)(?:admissions?|admittance|entry|entrance|tickets?|pricing)(?:_|$)"
)
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_CURRENCY = r"(?:usd|dollars?|euros?)\b"
PLUS = r"\+(?!\s*(?:\w+ )?(?:tax(?:es)?|fees?)\b)"  # "18+" and "$29+", not "$29 + tax"
_MARKED = re.compile(
    rf"[$\u20ac\u00a3]\s?{_NUMBER}(?:\s?[-\u2013]\s?{_NUMBER})?"
    rf"|(?<!\d)(?<!\d,){_NUMBER}\s?{_CURRENCY}",
    re.IGNORECASE,
)
_BARE_AMOUNT = re.compile(
    rf"(?<![\d:/.,-]){_NUMBER}"
    r"(?![\d:%-]|/(?!\s?(?:person|adult|child|student|senior|ticket|visitor|guest|group|car|day)\b)"
    r"|[.,]\d|\s*(?:[ap]\.?m\b|st\b|nd\b|rd\b|th\b|years?\b|"
    rf"{PLUS}|(?:and|&|or) (?:under|up|over|older|above)))",
    re.IGNORECASE,
)
_DASHES = re.compile(r"[\u2010-\u2015\u2212]")
_YEARS = r"(?:years?|yrs?)\b"
_AGE = re.compile(
    rf"(?:\b(?:ages?|aged|under|over)\s*\d+(?:\s*(?:-|to)\s*\d+)?\+?(?:\s*{_YEARS})?"
    r"|(?<![\d.,$\u20ac\u00a3])(?<![$\u20ac\u00a3]\s)(?<!usd)(?<!usd\s)\d{1,3}"
    rf"(?:(?:\s*(?:-|to)\s*\d{{1,3}}|{PLUS})(?=[\s):]+(?:(?:from|under|over|up to|only) )?"
    r"(?:usd?\s?)?[$\u20ac\u00a3]?\s?\d)"
    rf"|(?:\s*(?:-|to)\s*\d{{1,3}}|\+)?\s*{_YEARS}"
    r"|\s*(?:and|&|or) (?:under|up|over|older|above|younger)))"
    rf"(?!\d|[.,]\d|\+|\s*(?:(?:-|to)\s*\d|{_CURRENCY}(?!\s*\d)))",  # "under 29 dollars" is a price
    re.IGNORECASE,
)
_RANGE = re.compile(rf"{_NUMBER}(?:\s*(?:-|to)\s*{_NUMBER})?")


def without_ages(text: str) -> str:
    """The 18-64 taken out of "Adults 18-64: $29"; the text itself when nothing else is left.
    A bare "18-64" or "18+" is an age only right before a price: "29+ plus $3" is a price."""
    text = re.sub(r"\s+", " ", _DASHES.sub("-", text))
    rest = _AGE.sub(" ", text)
    return rest if re.search(r"\d", rest) else text


def prices_in(value: str) -> set[str]:
    """Every price a claim states: its first number, with the end of its range, and every
    number marked as money."""
    text = without_ages(value)
    first = _RANGE.search(text)
    stated = " ".join([first[0] if first else "", *(m[0] for m in _MARKED.finditer(text))])
    return {normalize(n, "money") for n in re.findall(_NUMBER, stated)}


def value_kind(field: str, value: str) -> Kind:
    """What a claim is really about: its name, or its value when the name does not say."""
    kind = kind_for(field)
    if kind != "text":
        return kind
    if re.match(r"\s*https?://", value):
        return "url"
    if re.search(r"[$\u20ac\u00a3]\s?\d|\d\s?(?:usd|dollars?)\b", value, re.IGNORECASE):
        return "money"
    if _PHONE_RE.search(value):
        return "phone"
    return "date" if _dates_in(value) else "text"


def _trim_url(token: str) -> str:
    """Drop prose punctuation after a link; a closing bracket stays when the link opened it."""
    opener = {")": "(", "]": "["}
    token = token.rstrip(".,;:\"'")
    while token[-1:] in opener and token.count(token[-1]) > token.count(opener[token[-1]]):
        token = token[:-1].rstrip(".,;:\"'")
    return token


def _amounts_in(text: str) -> list[str]:
    """Numbers that are prices: the marked ones, else any that is not a time, date or age."""
    marked = [n for m in _MARKED.finditer(text) for n in re.findall(_NUMBER, m[0])]
    return marked or [m[0] for m in _BARE_AMOUNT.finditer(text)]


_TOKEN = re.compile(r'[^\s<>"|\u2013\u2014\u201c\u201d]*')
_TOKEN_REACH = 2000  # no price, date, phone number or link is longer; keeps a hostile page cheap


def _whole_quotes(excerpt: str, document: str) -> list[str]:
    """Every place the excerpt stands on the page, with the words at its ends completed: the
    model picks where a quote ends, and "$29" cut out of "$29.50" is another price."""
    found = []
    at = document.find(excerpt)
    while excerpt and at >= 0:
        end = at + len(excerpt)
        head = _TOKEN.match(document[max(at - _TOKEN_REACH, 0) : at][::-1])
        tail = _TOKEN.match(document[end : end + _TOKEN_REACH])
        after = tail[0] if tail else ""
        found.append((head[0][::-1] if head else "") + excerpt + after)
        at = document.find(excerpt, end + len(after))  # the rest of this word is covered
    return found


def _places_of(value: str, text: str) -> Iterator[re.Match[str]]:
    """Where the value stands in the text, not as part of a longer number (9 is not in 9:30) or
    word ("open" is not in "reopen")."""
    if not value:
        return iter(())
    before = r"(?<!\w)(?<!\bnon-)" if value[:1].isalnum() else ""
    before += r"(?<!\d[.,:/])" if value[:1].isdigit() else ""
    after = r"(?!\w)" if value[-1:].isalnum() else ""
    after += r"(?![.,:/]\d)" if value[-1:].isdigit() else ""
    return re.finditer(before + re.escape(value) + after, text)


def _has_text(value: str, text: str) -> bool:
    return any(True for _ in _places_of(value, text))


# Turns the words after it around: "closed Tuesday" does not say "Tuesday" to days_open.
_TURNS = re.compile(r"(?:\b(?:not|no|never|cannot|without|closed(?: on)?)|n['\u2019]t)\s$")


def _words_of(claim: Claim, text: str) -> str:
    """The text to compare. An address stands on two lines or one, with or without a comma."""
    text = normalize(text, "text")
    return re.sub(r"[\s,]+", " ", text) if "address" in claim.field.lower() else text


def _says_text(claim: Claim, text: str) -> bool:
    """The text has the value somewhere without a "not" or "closed" right before it, unless
    "closed" is what the field asks for (closed_days)."""
    places = _places_of(_words_of(claim, claim.value), _words_of(claim, text))
    text = _words_of(claim, text)
    asked = "clos" in claim.field.lower()
    return any(asked or not _TURNS.search(text[max(m.start() - 20, 0) : m.start()]) for m in places)


def _value_in_excerpt(claim: Claim, excerpt: str, document: str, host: str) -> bool:
    # An admission field is a price even without "fee" in its name. A text value that states
    # its own limit ("free for members") is checked as text.
    named = _PRICED_NAME.search(claim.field.lower()) is not None
    bare = FREE_VALUE.fullmatch(claim.value.strip()) and not FREE_EXTRA.search(
        claim.field.replace("_", " ")
    )
    admission = claim.kind == "text" and bool(named or bare)
    if admission and re.search(r"\bfree\b", claim.value.lower()) and FREE_EXTRA.search(claim.value):
        return False
    if (admission or claim.kind == "money") and means_free(claim.field, claim.value):
        return quoted_free(claim.field, excerpt, document, host)
    if claim.kind == "text" and not _said_on_its_line(claim, excerpt, document):
        return False
    return _states(claim, excerpt) and any(
        _states(claim, quote) for quote in _whole_quotes(excerpt, document)
    )


def _said_on_its_line(claim: Claim, excerpt: str, document: str) -> bool:
    """With the words before the quote on its line: the model picks where a quote starts."""
    at = document.find(excerpt)
    while excerpt and at >= 0:
        start = max(document.rfind("\n", 0, at) + 1, at - 40)
        if _says_text(claim, document[start : at + len(excerpt) + 1]):
            return True
        at = document.find(excerpt, at + len(excerpt))
    return False


def _names_another(claim: Claim, site: str, document: str, compared: Collection[str]) -> bool:
    """In a comparison, the page's address or title names the other institution and nothing on
    the page names the one this field is about: the model put a fact under the wrong name."""
    page = re.sub(r"[^a-z0-9]", "", site.lower())
    mine = names_in(claim.field)
    for other in compared:
        theirs = names_in(other)
        ours_only = [w for w in mine if w not in theirs]
        theirs_only = [w for w in theirs if w not in mine]
        if not ours_only or not theirs_only or not all(w in page for w in theirs_only):
            continue
        if all(w in page for w in ours_only):
            continue
        phrase = r"\b" + r"\W+".join(map(re.escape, ours_only)) + r"\b"
        if not re.search(phrase, document, re.IGNORECASE):
            return True
    return False


# An occasion is one dated or named happening, not the schedule: hours that hold only
# for it must not stand in for the general hours a _hours field asks for. Day-of-week
# names and today/weekend words are the schedule's own vocabulary, not occasions.
_OCCASION = re.compile(
    r"\b(?:"
    r"special(?:ly)? (?:event|exhibit(?:ion)?|program|performance|screening)|"
    r"one[- ](?:night|day|time) (?:event|only)|"
    r"(?:late|after[- ]hours|extended[- ]hours|holiday|festival|member|donor|"
    r"seasonal|summer|winter|spring|fall) (?:hours?|nights?|weekend|event)|"
    r"tonight|this (?:friday|saturday|sunday|weekend|month)|"
    r"event hours?|for (?:this|the) (?:event|occasion)|"
    # A dated occasion phrased with no trailing hours-word still limits the times
    # it states: "during the festival, open until 10 pm" (REV-MU2).
    r"(?:during|for) (?:this|the) (?:festival|fair|celebration|event)"
    r")\b",
    re.IGNORECASE,
)


def _occasion_limited(claim: Claim, excerpt: str) -> bool:
    """An hours claim whose own quote is about an occasion: the times it proves are the
    occasion's, not the place's regular hours, so they cannot confirm a _hours field
    (REV-MC F6). The page may carry both; only the occasion's times are quoted here."""
    return bool(re.search(r"hours?|open", claim.field)) and bool(_OCCASION.search(excerpt))


def _states(claim: Claim, excerpt: str) -> bool:
    quoted = _has_text(_words_of(claim, claim.value), _words_of(claim, excerpt))
    if claim.kind == "date":  # a value may be a range: every date in it must be in the excerpt
        dates = _dates_in(claim.value)
        wanted = dates or {normalize(claim.value, "date")}
        # "March 1 - June 30, 2027": the start has no year, so only the page's own words prove it.
        more = dates and re.search(r"\d", _DATE.sub(" ", claim.value))
        return wanted <= _dates_in(excerpt) and (not more or quoted)
    if claim.kind == "money":
        value = normalize(claim.value, "money")
        if value == "0.00":  # a bare 0 in the text can be anything
            return False
        amounts = {normalize(n, "money") for n in _amounts_in(excerpt)}
        marked = " ".join(m[0] for m in _MARKED.finditer(claim.value))
        said = re.findall(_NUMBER, marked or claim.value)
        others = re.search(r"\d", _MARKED.sub(" ", claim.value)) if marked else len(said) > 1
        if others:  # "Ages 13-17 $29": the price of that age, not one near it
            return quoted and value in amounts
        return {value, *(normalize(n, "money") for n in said)} <= amounts
    if claim.kind == "url":
        links = {normalize(_trim_url(m[0]), "url") for m in re.finditer(r"https?://\S+", excerpt)}
        return normalize(claim.value, "url") in links
    if claim.kind == "phone":
        phones = {normalize(m[0], "phone") for m in _PHONE_RE.finditer(_dialled(excerpt))}
        more = re.search(r"\d", _PHONE_RE.sub(" ", _dialled(claim.value)))  # an extension, hours
        return normalize(claim.value, "phone") in phones and (more is None or quoted)
    return quoted


def verify_claims(
    claims: list[Claim],
    evidence_by_id: dict[UUID, EvidenceRecord],
    documents_by_sha: dict[str, str],
    *,
    now: datetime,
    denied_urls: frozenset[str] = frozenset(),
    compared: Collection[str] = (),
) -> list[VerifiedClaim]:
    """denied_urls: normalized destinations the URL policy refused (private, local,
    non-http). A page may link to them; RELAY never hands one to the user.
    compared: in a comparison, the names of the facts asked for."""
    out: list[VerifiedClaim] = []
    for claim in claims:
        ev = evidence_by_id.get(claim.evidence_id)
        if ev is None:
            out.append(VerifiedClaim(claim=claim, supported=False, reason="evidence not found"))
            continue
        doc = documents_by_sha.get(ev.doc_sha256)
        if claim.kind == "url" and normalize(claim.value, "url") in denied_urls:
            reason = "destination not public"
        elif now - ev.retrieved_at > MAX_EVIDENCE_AGE:
            reason = "evidence older than 24h"
        elif doc is None or ev.excerpt not in doc:
            reason = "excerpt not found in document"
        elif not _value_in_excerpt(claim, ev.excerpt, doc, urlsplit(ev.url).hostname or ""):
            reason = NOT_IN_QUOTE
        elif _occasion_limited(claim, ev.excerpt):
            reason = "hours of an occasion, not the regular schedule"
        elif _names_another(claim, f"{ev.url} {page_title(doc)}", doc, compared):
            reason = OTHER_INSTITUTION
        else:
            reason = "supported by source text"
        out.append(
            VerifiedClaim(
                claim=claim, supported=reason.startswith("supported"), reason=reason, evidence=ev
            )
        )
    return out


def _on_site(url: str, sites: Collection[str]) -> bool:
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == site or host.endswith(f".{site}") for site in sites)


def _own_sites(intent: Intent) -> set[str]:
    return {host for o in intent.allowed_origins if (host := origin_host(o))}


def _named_after(url: str, field: str) -> bool:
    """The site's name is made of the institution's own words: woodmeremuseum.org for
    woodmere_art_museum_adult_fee. Then it is their site, whatever address the model knew."""
    label = ((urlsplit(url).hostname or "").lower().split(".")[-2:] or [""])[0].replace("-", "")
    own = names_in(field)
    words = [
        *(w for w in own if len(w) > 2),
        *(w for w in field.lower().split("_") if w in _KINDS_OF_PLACE),
    ]
    made = re.fullmatch(rf"(?:the)?(?:{'|'.join(map(re.escape, words))}){{2,}}", label)
    # Every one of them: newmuseum.org is not the Museum of the City of New York.
    return bool(own) and made is not None and all(w in label for w in own)


_KINDS_OF_PLACE = frozenset("museum museums art arts center institute national park zoo".split())


def _changes(claim: Claim) -> bool:
    """A price or opening hours: true on the day the page was written, not forever."""
    return claim.kind == "money" or bool(re.search(r"hours|days|open|admission", claim.field))


def _answer_key(claim: Claim) -> str:
    """ "free", "$0" and "Admission is free" are one answer."""
    free = means_free(claim.field, claim.value)
    return "0.00" if free else same_fact_key(claim.value, claim.kind)


class _Settled(NamedTuple):
    confirmed: list[ReceiptClaim]
    uncertain: list[ReceiptClaim]
    open: bool = False  # the first of several pages that may answer: not a verified answer


def _settle(intent: Intent, items: list[VerifiedClaim], named: str | None) -> _Settled:
    """What the pages together say about one field. The organization's own site comes before any
    other, or an official one when the own site is not known: a guide cannot overrule the museum.
    Among pages of the same standing the more current comes first, and one that disagrees leaves
    the field unconfirmed. named: the page the person gave, which is current by their choice."""
    sites = _own_sites(intent)

    def official(v: VerifiedClaim) -> bool:
        return v.evidence is not None and classify_source(v.evidence.url, intent) == "OFFICIAL"

    def standing(v: VerifiedClaim) -> bool:
        own = v.evidence is not None and _on_site(v.evidence.url, sites)
        return own if sites else official(v)

    def age(v: VerifiedClaim) -> int:
        if v.evidence is None or intent.task_type == "EXTRACT":
            return PLAIN
        if named and same_fact_key(named, "url") == same_fact_key(v.evidence.url, "url"):
            return PLAIN
        return page_rank(v.evidence.url, v.evidence.retrieved_at.year, v.claim.field)

    supported = [v for v in items if v.supported]
    if sites and supported and not any(standing(v) or official(v) for v in supported):
        # The model guessed the address wrong when the site found carries the very name.
        sites |= {
            host
            for v in supported
            if v.evidence is not None
            and _named_after(v.evidence.url, v.claim.field)
            and (host := origin_host(v.evidence.url))
        }
    best = any(map(standing, supported))
    if not supported:
        return _Settled([], [_receipt_claim(v) for v in items])
    elsewhere = bool(sites) and not best and not any(map(official, supported))
    if elsewhere and intent.task_type != "EXTRACT":  # there the person named the page
        return _Settled([], [_receipt_claim(v, NOT_OWN_SITE) for v in items])
    top = [v for v in items if standing(v) >= best]
    newest = min(age(v) for v in top if v.supported)
    if newest != PLAIN and any(_changes(v.claim) for v in top):
        return _Settled([], [_receipt_claim(v, NOT_CURRENT) for v in items])
    dated = [v for v in top if age(v) > newest]
    top = [v for v in top if age(v) <= newest]
    answers = {_answer_key(v.claim) for v in top}
    is_open = False
    if len(answers) == 1:
        [answer] = answers
        doubt = OUTRANKED
    elif own := _page_that_answers(intent, top) if best else None:
        answer, doubt, is_open = own, ALTERNATIVE, True
    else:
        return _Settled([], [_receipt_claim(v) for v in items])
    # An unproven repeat of the answer is neither proof nor doubt.
    return _Settled(
        [_receipt_claim(v) for v in supported if _answer_key(v.claim) == answer],
        [
            _receipt_claim(v, MORE_CURRENT if v in dated else doubt)
            for v in items
            if _answer_key(v.claim) != answer
        ],
        is_open,
    )


def _page_that_answers(intent: Intent, claims: list[VerifiedClaim]) -> str | None:
    """Several pages of one site can answer "where do I ...". The first one that was read and
    says so of itself; a link is only a page nobody has opened yet."""
    if intent.task_type != "NAVIGATE":
        return None
    for v in claims:
        if v.supported and v.claim.kind == "url" and v.evidence is not None:
            answer = _answer_key(v.claim)
            if answer == same_fact_key(v.evidence.url, "url"):
                return answer
    return None


def build_receipt(
    intent: Intent,
    verified: list[VerifiedClaim],
    blocked_code: str | None,
    *,
    named: str | None = None,
) -> Receipt:
    confirmed: list[ReceiptClaim] = []
    uncertain: list[ReceiptClaim] = []
    open_fields: set[str] = set()
    by_field: dict[str, list[VerifiedClaim]] = {}
    for v in verified:
        by_field.setdefault(v.claim.field, []).append(v)
    for field, made in by_field.items():
        # A page about another institution says nothing about this field, for or against.
        items = [v for v in made if v.reason != OTHER_INSTITUTION] or made
        settled = _settle(intent, items, named)
        confirmed += settled.confirmed
        uncertain += settled.uncertain
        if settled.open:
            open_fields.add(field)
    confirmed_fields = {c.field for c in confirmed}
    claimed_fields = confirmed_fields | {c.field for c in uncertain}
    # A field with an uncertain claim is listed under uncertain, not as "Not published".
    missing = [
        {"field": f, "value": NOT_PUBLISHED}
        for f in intent.success_predicate
        if f not in claimed_fields
    ]
    if blocked_code is not None:
        status: Literal["VERIFIED", "PARTIAL", "BLOCKED"] = "BLOCKED"
    elif all(f in confirmed_fields - open_fields for f in intent.success_predicate):
        status = "VERIFIED"
    else:
        status = "PARTIAL"
    return Receipt(
        status=status,
        confirmed=confirmed,
        uncertain=uncertain,
        missing=missing,
        next_action=None if status == "BLOCKED" else _next_action(intent, verified, confirmed),
        blocked_code=blocked_code,
    )


def _next_action(
    intent: Intent, verified: list[VerifiedClaim], confirmed: Sequence[Claim]
) -> dict[str, str] | None:
    if intent.task_type == "NAVIGATE":
        for c in confirmed:
            if c.kind == "url":
                return {"label": "Open destination", "url": c.value}
    confirmed_ids = {c.evidence_id for c in confirmed}
    ranked = sorted(
        (v.evidence for v in verified if v.evidence is not None),
        key=lambda e: (e.id not in confirmed_ids, e.source_quality != "OFFICIAL"),
    )
    if not ranked:
        return None
    best = ranked[0]
    label = "Open official page" if best.source_quality == "OFFICIAL" else "Open source page"
    return {"label": label, "url": best.url}


def classify_source(url: str, intent: Intent) -> SourceQuality:
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    # <locality>.<state>.us is a government namespace; second-level .us is open registration.
    state_us = re.search(r"\.[a-z]{2}\.us$", host) is not None
    if (
        host in _REGISTRY["hosts"]
        or state_us
        or any(host.endswith(s) for s in _REGISTRY["suffixes"])
    ):
        return "OFFICIAL"
    if _on_site(url, _own_sites(intent)):
        return "ORGANIZATION"
    return "THIRD_PARTY"
