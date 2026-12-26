"""Does the page say that the fee a field names is free? (owner decision, 2026-12-25)

"Free" counts as a price of zero only when the text ties it to that same fee, for everyone it
names and without a condition. The clause that says so must consist entirely of words known to
be harmless: one unknown word ("Sundays", "pass", "shop") and it does not count. Looking for
words that restrict instead would miss the next phrasing nobody thought of. A missed "free"
costs one answer; a wrong one is a false VERIFIED."""

import re


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# "There is no entrance fee" says that admission is free (owner decision, 2026-12-25). It is read
# as "free entrance", so every limit on "free" applies to it too.
_NO_FEE = re.compile(
    r"\b(?:there(?: is| are|['\u2019]s) )?no "
    r"(?:(?P<fee>(?:general )?(?:admission|entrance|entry)) (?:fees?|charges?)"
    r"|(?:fee|charge) for (?P<for>admission|entrance|entry))"
    r"(?: (?:is |are )?(?:charged|required|collected))?(?![\w-])",
    re.IGNORECASE,
)
# Other plain ways to say it, read as "free entrance" too: "does not charge an entrance fee",
# "entrance fees are not charged", "there is no fee to enter the park".
_NEVER_CHARGED = re.compile(
    r"\bdo(?:es)?(?: not|n['\u2019]t) charge (?:an? |any )?(?:general )?"
    r"(?:admission|entrance|entry)(?: (?:fees?|charges?))?(?![\w-])"
    r"|\b(?:admission|entrance|entry) (?:fees?|charges?) (?:is|are) (?:not|never) "
    r"(?:charged|collected|required)(?![\w-])",
    re.IGNORECASE,
)
_NO_FEE_TO_ENTER = re.compile(
    r"\b(?:there(?: is| are|['\u2019]s) )?no (?:(?:admission|entrance|entry) )?"
    r"(?:fees?|charges?|cost) to (?:enter|visit)(?P<to> (?=\w))?(?![\w-])",
    re.IGNORECASE,
)
FREE_VALUE = re.compile(
    r"(?:(?:admission|entry|entrance) )?free(?: (?:admission|entry|entrance|of charge))?"
    rf"|(?i:{_NO_FEE.pattern})"
)
_ADMISSION = _words("admission admissions admittance entry entrance ticket tickets")
_EXTRAS = _words(
    "shipping delivery trial trials cancel cancellation cancellations refund refunds return "
    "returns parking wifi internet shuttle shuttles"
)
FREE_EXTRA = re.compile(rf"\b(?:{'|'.join(sorted(_EXTRAS))}|wi-fi)\b", re.IGNORECASE)
AUDIENCE = {
    word: group
    for group, words in {
        "adult": "adult adults",
        "child": "child children kid kids",
        "infant": "infant infants baby babies toddler toddlers",
        "youth": "youth youths teen teens",
        "senior": "senior seniors",
        "student": "student students",
        "member": "member members",
        "military": "military veteran veterans",
        "teacher": "teacher teachers educator educators",
        "resident": "resident residents",
    }.items()
    for word in words.split()
}
# Words in a field name that do not say which fee it is.
_NEUTRAL = _words(
    "fee fees price prices pricing cost costs general regular standard base total amount "
    "museum park visit visitor visitors online onsite is"
)
_NOT_A_NAME = _words("phone number hours address url link in on for contact daily annual")
_BE = _words("is are be remains always completely absolutely totally entirely")
# Harmless anywhere in the clause.
_PLAIN = _words(
    "free the this our we all general regular standard basic museum to at for of fee fees price "
    "prices cost costs everyone everybody visitors guests enjoy it and"
)
_PLAIN_PHRASES = re.compile(
    r"\b(?:every day|each day|all day|all year(?:[ -]round)?|year[ -]round|daily|of charge"
    r"|open to (?:the public|all|everyone)|(?:to|for) the public|for all ages"
    r"|(?:we|(?:the )?museum) (?:always )?offers?|national military park)\b"
)
_FREE_TO_VISIT = re.compile(
    r"\bfree (?:to (?:visit|enter|attend)|(?:and )?open to (?:the public|all|everyone)"
    r"|(?:to|for) (?:all(?! ages)|everyone)(?: (?:visitors|guests))?)\b"
)
_AGE_WORDS = _words("under over and ages age aged years old up younger older")
_AGE_NEUTRAL = _words("and ages age aged years old")
# Sold apart from admission: a sentence made of these and plain words prices only them.
_SEPARATE = _words(
    "special exhibition exhibitions exhibit exhibits tour tours guided audio guide guides film "
    "films imax planetarium"
)
# Parts of a place, not the place: "the library" at the Morgan Library & Museum.
_PARTS = _words(
    "memorial library garden gardens park gallery galleries shop store cafe restaurant theater "
    "theatre zoo house tower grounds collection aquarium planetarium center annex plaza"
)
_EXTRAS_OR_SEPARATE = dict.fromkeys(_EXTRAS | _SEPARATE, "")
# In an institution's name, but too common to tell two of them apart.
_GENERIC_NAME = _words(
    "art arts center centre institute museum museums national american city state historic "
    "historical site battlefield of the and"
)
# Part of a name that the own page often leaves out: "Admission is free" at smithplayground
# .org answers for the Smith Memorial Playground.
_NAME_ONLY = _words("memorial building")
_NUMBERS = dict(
    zip(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen twenty twenty-one".split(),
        map(str, range(1, 22)),
        strict=True,
    )
)
_AGE_IN_WORDS = re.compile(
    rf"\b(?:{'|'.join(sorted(_NUMBERS, key=len, reverse=True))})"
    r"(?= (?:(?:and|or|&) (?:under|younger|over|older|up)|years?)\b)",
    re.IGNORECASE,
)
# The whole sentence says that a pass is on sale, and nothing about who pays without one.
_PASS_ON_SALE = re.compile(
    r"\s*(?:the |an? |our )?(?:(?:america the beautiful|national parks?|interagency|annual|senior|"
    r"access|military)(?:,? (?:and |or )?)?){1,4} ?pass(?:es)? (?:is|are|can be|may be) "
    r"(?:also )?(?:sold|bought|purchased|available|for sale)"
    r"(?: (?:here|online|at|in|the|our|visitors?|center|desk|store|shop|gate|entrance))*\s*[.!]?"
)
# Harmless in another clause of the same sentence: "donations welcome", "tickets not required".
_ASIDE = _words(
    "a an donation donations welcome appreciated suggested accepted encouraged recommended "
    "reservation reservations timed advance no or not required needed necessary"
)
_NEEDED = _words("required needed necessary")
# A line that starts with one of these belongs to the statement before it.
_LIMIT = (
    r"(?:for|on|with|when|if|except|excluding|excludes?|excluded|until|till|only|during|after|"
    r"before|unless|from|between|through|while|where|who|by|first|second|third|last|every|"
    r"today|weekdays?|weekends?|holidays?|(?:mon|tues|wednes|thurs|fri|satur|sun)days?|"
    r"mornings?|evenings?|nights?|win|select|selected|some|certain|limited|eligible|qualif\w+)"
)
_LIMITS = re.compile(rf"\b{_LIMIT}\b")
_CONTINUES = re.compile(rf"(?!https?:)\s*(?:[a-z(*\u2020\u2021]|(?i:{_LIMIT}\b))")
_DAYS = re.compile(r"\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\b")
# In a sentence or line beside the statement, one of these may limit it.
_CUE = re.compile(
    r"\b(?:only|except\w*|exclud\w*|unless|not apply|valid|proof|eligib\w*|qualif\w*|member\w*|"
    r"must|offers? ends?|ends|expires?|until|show|present|\w*card|id|groups?|schools?|"
    r"january|february|march|april|june|july|august|september|october|november|december|"
    r"may \d+|\w*residen\w*|weekdays?|weekends?|holidays?|first|second|third|last|this|today|"
    r"tonight|lectures?|concerts?|festivals?|screenings?|workshops?|coupons?|vouchers?|"
    r"everyone else|others|otherwise|regular price|full price|free days?|"
    r"(?:community|family|open|opening|special) days?|event|events|win|purchase|pass|passes)\b"
)
_HOURS = re.compile(r"\s*(?:we are |the museum is )?(?:closed|open(?! house)|hours)\b")
# "Open to the public" says when; "open to cardholders" says who.
_ACCESS = re.compile(
    r"\b(?:open(?: \w+)? (?:to|for|with|by|if|when|upon)|closed to)\b(?P<who>[^,.;!?]*)"
)
# Limits nobody: "visitors of all ages", "extended hours".
_ANYONE_ANYTIME = re.compile(
    r"\ball ages\b|\b(?:extended|longer|regular|normal|holiday|summer|winter) hours\b"
)
_WHEN = _words(
    "a an am pm noon midnight day days daily week year round season through thru until from in on "
    "public visit mon tue tues wed thu thurs fri sat sun monday tuesday wednesday thursday friday "
    "saturday sunday mondays tuesdays wednesdays thursdays fridays saturdays sundays weekdays "
    "weekends every each hour hours dawn dusk sunrise sunset morning afternoon evening except "
    "holiday holidays thanksgiving christmas eve new january february march april may june july "
    "august september october november december"
)
_DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?s?"
_DAY_RANGE = re.compile(rf"\b{_DAY}\s*(?:-|\u2013|\u2014|to|thru|through)\s*{_DAY}\b")
_DAY_ROW = re.compile(
    rf"\s*{_DAY}\b[^a-z]*(?:(?:[ap]\.?m|noon|closed|to)\b[^a-z]*)*", re.IGNORECASE
)
# Headings that say nothing about who or when.
_HEADING = _words(
    "visit visiting plan planning your information info hours rates welcome location directions "
    "details overview passes know before you go how much what does faq about a us & policy "
    "daily today admissions getting here open ages"
)
_FREE_START = re.compile(r"\s*free(?![\w-])", re.IGNORECASE)
_FOOTNOTE = re.compile(r"\S\s?[*\u00a7\u2020\u2021\u00b9\u00b2\u00b3]")
_MONEY = re.compile(
    r"[$\u20ac\u00a3]\s?\d|\b\d[\d.,]*\s?(?:usd|dollars?|euros?|pounds)\b", re.IGNORECASE
)
_AMOUNT = re.compile(rf"(?:{_MONEY.pattern})[\d.,]*(?<![.,])", re.IGNORECASE)
_DONATION = _words("donation donations")
_VISITORS = "|".join(sorted(["visitors?", "guests?", r"non-?\w+", *AUDIENCE]))
_EXTRA_NAMES = "|".join(sorted(_EXTRAS | _DONATION))
# Whose extra it is: "visitor parking", "parking for guests".
_ITS_AUDIENCE = re.compile(
    rf"\b(?:{_VISITORS}) (?=(?:{_EXTRA_NAMES})\b)"
    rf"|\b(?P<extra>{_EXTRA_NAMES}) for (?:all )?(?:{_VISITORS})\b"
)
# Says how an amount is counted, not what it buys.
_COUNTED = re.compile(
    r"\bper [\w-]+|\b(?:including|includes|plus|with) (?:sales )?(?:tax(?:es)?|vat)\b"
)
# Beside an extra, one of these means that the amount buys something else too.
_NOT_JUST = _words(
    "including includes include included with plus pay pays visitor visitors guest guests everyone "
    "everybody else others person people"
)
_MERIDIEM = re.compile(r"\b([ap])\.\s?m\b\.?", re.IGNORECASE)
_TITLE = re.compile(r"^Page title: (.*)$", re.MULTILINE)
_ZERO = re.compile(r"[$\u20ac\u00a3]\s?0(?:\.00?)?(?![.,]?\d)")
# No digits before the "@": "$25@door" is a price.
_URL = re.compile(r"(?:https?://|www\.)\S+|(?<![\w$.@+-])[A-Za-z][A-Za-z._+-]*@[\w-]+(?:\.[\w-]+)+")
_SENTENCE = re.compile(r"(?:[^.;!?\n]|\.(?=\d))+[.;!?]?")  # keeps its end mark
_CLAUSE = re.compile(r",(?!\d)|\b(?:but|while|although|though|plus)\b")


def _as_free(text: str) -> str:
    # A capital still starts a new statement; a small letter goes on with the line above.
    def free(m: re.Match[str], entrance: str) -> str:
        return f"{'Free' if m[0][0].isupper() else 'free'} {entrance}"

    text = _NO_FEE_TO_ENTER.sub(lambda m: free(m, "entrance to " if m["to"] else "entrance"), text)
    text = _NEVER_CHARGED.sub(lambda m: free(m, "entrance"), text)
    return _NO_FEE.sub(lambda m: free(m, m["fee"] or m["for"]), text)


def means_free(field: str, value: str) -> bool:
    """The claimed value says free and states no limit of its own: "free", "$0", "always free",
    "Admission is free". "Free for members" is another claim: it carries its condition."""
    text = re.sub(r"\s+", " ", value).strip().rstrip(".!").lower()
    if _ZERO.fullmatch(text) or says_free(field, value):
        return True
    tokens = set(_tokens(_PLAIN_PHRASES.sub(" ", _FREE_TO_VISIT.sub("free", text))))
    return "free" in tokens and tokens <= _PLAIN | _BE | _ADMISSION


def page_title(document: str) -> str:
    titled = _TITLE.findall(document)
    return titled[-1] if titled else ""


def names_in(field: str) -> list[str]:
    """The words of a field name that can say whose fact it is: "franklin", not "adult fee"."""
    common = _NEUTRAL | _GENERIC_NAME | _ADMISSION | _AGE_WORDS | AUDIENCE.keys() | _NOT_A_NAME
    return [w for w in field.lower().split("_") if w and w not in common]


def quoted_free(field: str, excerpt: str, document: str, host: str = "") -> bool:
    """The excerpt says it, and still does with what surrounds it on the page: the model picks
    the quote, and "Admission is free" may go on "for members", there or on the next line."""
    title = page_title(document).lower()
    # "Fees & Passes" is an ordinary title.
    if _CUE.search(
        re.sub(r"\bpass(?:es)?\b", " ", title)
    ):  # "First Friday at the museum": the page is about an occasion
        return False
    site = f"{host} {title}".strip()
    if not says_free(field, excerpt, site):
        return False
    at = document.find(excerpt)
    while at >= 0:
        if says_free(field, _surroundings(document, at, at + len(excerpt)), site):
            return True
        at = document.find(excerpt, at + 1)
    return False


def _surroundings(document: str, start: int, end: int) -> str:
    """The quoted lines, the two before and what follows, without a table of opening hours."""
    first = document.rfind("\n", 0, start) + 1
    last = document.find("\n", end)
    last = len(document) if last < 0 else last
    before = [line for line in document[:first].split("\n")[-12:] if line.strip()]
    rows = [line for line in before if _DAY_ROW.fullmatch(line)]
    if len(rows) >= 4:
        before = [line for line in before if line not in rows]
    before = before[-2:]
    after: list[str] = []
    for line in (raw for raw in document[last:].split("\n") if raw.strip()):
        # The next two lines, then every line that goes on with them: "for all visitors".
        ours = re.match(r"Page (?:address|title): |https?://", line)
        if ours or (len(after) >= 2 and not _CONTINUES.match(line)):
            break
        if not _URL.fullmatch(line.strip()):
            after.append(line)
    return "\n".join([*before, document[first:last], *after])


def _heads_a_limit(line: str) -> bool:
    """A short heading that limits what follows it: "On Sundays", "Members"."""
    tokens = _tokens(line.lower())
    limited = _LIMITS.search(line.lower()) or any(t in AUDIENCE for t in tokens)
    return len(tokens) <= 4 and bool(limited) and not _MONEY.search(line)


def _limits_access(
    sentence: str,
    allowed: frozenset[str] | set[str],
    apart: frozenset[str] | set[str] = frozenset(),
) -> bool:
    """It says who may come in, or on what terms: "open to cardholders", "open with a pass".
    `apart` is what is sold apart from the fee: "tours are open by appointment" limits tours."""
    text = _ANYONE_ANYTIME.sub(" ", sentence)
    for match in _ACCESS.finditer(text):
        subject = _tokens(text[: match.start()].split(",")[-1])
        while subject and subject[-1] in _BE | {"only", "also", "now"}:
            subject.pop()
        if subject and subject[-1] in apart and not set(subject) & (_ADMISSION | {"and", "museum"}):
            continue
        if any(not t[0].isdigit() and t not in allowed | _WHEN for t in _tokens(match["who"])):
            return True
    return False


def _only_for_extras(sentence: str) -> bool:
    """Every amount is the price of an extra, not a price that comes with one: "parking is $15",
    not "non-members pay $25 including parking"."""
    sentence = _ITS_AUDIENCE.sub(lambda m: m["extra"] or "", _COUNTED.sub(" ", sentence))
    extras = _EXTRAS if set(_tokens(sentence)) & _NEEDED else _EXTRAS | _DONATION
    start = 0
    for amount in _AMOUNT.finditer(sentence):
        parts = [part for part in sentence[start : amount.start()].split(",") if part.strip(" :")]
        before = _tokens(parts[-1]) if parts else []
        after = _tokens(re.split(r"[,.;]", sentence[amount.end() :])[0])
        start = amount.end()
        near = next((i for i, token in enumerate(after[:3]) if token in extras), None)
        follows = (
            near is not None
            and "and" not in after[:near]
            and _just_an_extra(after[: near + 2], extras)
        )
        if not follows and not _just_an_extra(before, extras):
            return False
    return True


def _just_an_extra(tokens: list[str], extras: frozenset[str]) -> bool:
    named = bool(set(tokens) & extras)
    mixed = set(tokens) & (_NOT_JUST | _ADMISSION) or _people(tokens)
    return named and not mixed and not any(token.startswith("non") for token in tokens)


def _is_hours(sentence: str) -> bool:
    """Opening hours, not a limit: "Closed on Mondays", "Tuesday - Sunday 10-5". One day with a
    time ("Fridays 5-9") may be when it is free."""
    if _people(_tokens(sentence)) or re.search(r"\b(?:only|free)\b", sentence):
        return False
    if _limits_access(sentence, _PLAIN | _BE):
        return False
    if _HOURS.match(sentence):
        return True
    return _DAY_RANGE.search(sentence) is not None and re.search(r"\d", sentence) is not None


def says_free(field: str, excerpt: str, site: str = "") -> bool:
    """Some sentence says it, and nothing beside it ties "free" to the fee conditionally, names
    another price for it or may limit it. `site` is the page's host and title: a museum's own
    page need not repeat its name to be talking about its own admission."""
    words = {_NUMBERS.get(w, w) for w in field.lower().split("_") if w}
    if words & _EXTRAS:
        return False
    fee = _Fee(words, site.lower())
    text = _ZERO.sub(" Free ", _URL.sub(" weblink ", _MERIDIEM.sub(r"\1m", excerpt)))
    text = _AGE_IN_WORDS.sub(lambda m: _NUMBERS[m[0].lower()], text)
    found = False
    # Again once joined: the words may be spread over two lines.
    lines = _as_free(_join_lines(_as_free(text), fee)).split("\n")
    for n, line in enumerate(lines):
        for sentence in _SENTENCE.findall(line):
            verdict = fee.verdict(sentence)
            if verdict is False or (verdict and _FOOTNOTE.search(line)):
                return False
            if verdict and n and fee.under_a_heading(lines[n - 1]):
                return False
            if verdict is None and fee.limited_by(sentence):
                return False
            found = found or verdict is True
    return found


def _join_lines(text: str, fee: "_Fee") -> str:
    """One statement can span lines: a label and its cell, or a line and its condition."""
    joined: list[str] = []
    for line in (raw.strip() for raw in text.split("\n") if raw.strip()):
        previous = joined[-1] if joined else ""
        hours = _is_hours(line.lower()) or _is_hours(previous.lower())
        if previous and previous[-1] not in ".;!?" and not hours:
            label = bool(fee.items & set(_tokens(previous.lower())))
            cell = label and _FREE_START.match(line) and "free" not in previous.lower()
            if cell or _heads_a_limit(previous) or _CONTINUES.match(line):
                joined[-1] = f"{previous} {line}"
                continue
        joined.append(line)
    return "\n".join(joined).lower()


def _tokens(text: str) -> list[str]:
    found = re.findall(r"[\w$\u20ac\u00a3][\w$\u20ac\u00a3'\u2019-]*", text)
    return [re.sub(r"['\u2019]s?$", "", token) for token in found]


def _people(tokens: list[str]) -> set[str]:
    return {AUDIENCE[t] for t in tokens if t in AUDIENCE}


class _Fee:
    """Which fee a field names: what must be free, for whom, and the words that may say so."""

    def __init__(self, words: set[str], site: str) -> None:
        self.site = site
        self.audience = {AUDIENCE[w] for w in words if w in AUDIENCE}
        self.ages = {w for w in words if w.isdigit()}
        # "under 5" is not "over 5": only the field's own comparison is harmless.
        age_words = words & _AGE_WORDS | _AGE_NEUTRAL if self.ages else frozenset()
        self.named = words - AUDIENCE.keys() - _NEUTRAL - _ADMISSION - self.ages - age_words
        # What the statement must still name itself. A tour is not the museum that runs it.
        self.distinct = self.named - _GENERIC_NAME - _NAME_ONLY
        # A fee named only after the site it is on is the fee to get in: barnes_foundation_fee.
        address = site.split(" ")[0]
        whole = "." in address and all(w in address for w in self.distinct)
        admission = not self.named or bool(words & _ADMISSION) or (whole and bool(self.distinct))
        people = {w for w, group in AUDIENCE.items() if group in self.audience}
        self.items = set(_ADMISSION | people) if admission else set(self.named)
        self.allowed = (
            _PLAIN | _BE | words & _PARTS | self.items | self.named | people | self.ages | age_words
        )
        if site:
            self.allowed |= _GENERIC_NAME
        # "battlefield" alone is this place; "art_institute" is some institute.
        here = bool(self.named) and self.named <= {"battlefield", "site", "center", "centre"}
        by_site = here or all(w in site for w in self.distinct or self.named)
        by_site = by_site and admission and not self.named & _SEPARATE
        # "Smith Playground is free": the place itself is, not something in it.
        self.itself = frozenset(self.distinct if by_site and not self.audience else ())
        self.required = self.ages | (set() if by_site else self.named)

    def verdict(self, sentence: str) -> bool | None:
        """True: it is free. False: the fee and "free" are tied, but not plainly. None: neither."""
        if "|" in sentence:  # a table row: a label and one value, or it is unclear whose it is
            cells = sentence.strip().strip("|").split("|")
            clauses = [" ".join(cells)] if len(cells) <= 2 else [f"{sentence} columns"]
        else:
            clauses = [c for c in _CLAUSE.split(sentence) if c.strip()]
        found = False
        for i, clause in enumerate(clauses):
            visit = _FREE_TO_VISIT.search(clause) is not None
            tokens = _tokens(_PLAIN_PHRASES.sub(" ", _FREE_TO_VISIT.sub("free", clause)))
            itself = bool(self.itself) and self.itself <= set(tokens)
            if "free" not in tokens or not (visit or itself or self.items & set(tokens)):
                continue
            if not self._plain(tokens, visit or itself):
                if (visit or itself) and not self.items & set(tokens):
                    continue  # "feel free to visit our shop" is about something else
                return False
            asides = clauses[:i] + clauses[i + 1 :]
            if sentence.rstrip().endswith("?") or not all(map(self._harmless, asides)):
                return False
            found = True
        return True if found else None

    def priced(self, sentence: str) -> bool:
        """Another price, unless it is for an extra or for people the field does not name."""
        if not _MONEY.search(sentence):
            return False
        tokens = _tokens(sentence)
        if _only_for_extras(sentence):
            return False
        words = {t for t in tokens if not t[0].isdigit() and t[0] not in "$\u20ac\u00a3"}
        if words & _SEPARATE - self.named and words <= self.allowed | _SEPARATE:
            return False
        people = _people(tokens)
        other_age = bool(self.ages) and not self.ages & set(tokens)
        return not (self.audience and people and not people & self.audience) and not other_age

    def limited_by(self, sentence: str) -> bool:
        """A sentence beside the statement that prices the same fee or may restrict it."""
        if self.priced(sentence) or self._closed_to_some(sentence):
            return True
        if _is_hours(sentence) or _MONEY.search(sentence):
            return False
        plain = _PLAIN_PHRASES.sub(" ", sentence)
        if _PASS_ON_SALE.fullmatch(plain):
            return False
        # "For seniors." may head the statement; "bring the children" in a longer one does not.
        tokens = _tokens(plain)
        foreign = not self.audience and len(tokens) <= 6 and bool(_people(tokens))
        return bool(_CUE.search(plain) or _DAYS.search(plain)) or foreign

    def _closed_to_some(self, sentence: str) -> bool:
        return _limits_access(sentence, self.allowed, (_SEPARATE | _EXTRAS) - self.named)

    def under_a_heading(self, line: str) -> bool:
        """What stands under a heading belongs to it, and it may name an event or, on a page
        about several places, another one."""
        heading = set(_tokens(line))
        if line[-1] in ".;!?" or "free" in heading:
            return False
        if len(heading) > 8 or _is_hours(line) or _MONEY.search(line) or heading & _EXTRAS:
            return False
        known = self.allowed | _HEADING | _GENERIC_NAME | _ADMISSION | _ASIDE
        elsewhere = heading - known
        if self.distinct and elsewhere and not heading & self.distinct:
            return True
        return any(t not in self.site for t in elsewhere if not t.isdigit())

    def _plain(self, tokens: list[str], visit: bool) -> bool:
        present = set(tokens)
        extra = present - self.allowed
        parts = extra & _PARTS
        name = {t for t in extra - parts if self._in_site(t)}
        # A part counts only inside the full name: "the Morgan Library", not "the library".
        if parts and not (name and parts <= set(_tokens(self.site))):
            return False
        if tokens.count("free") != 1 or extra - parts - name:
            return False
        if not self.required <= present or _people(tokens) - self.audience:
            return False
        at = tokens.index("free")
        before, after = tokens[:at], tokens[at + 1 :]
        while after[:1] in (["general"], ["museum"]):
            after = after[1:]
        # "free admission", or the fee first: "admission is free", "the museum is free to visit".
        if after and after[0] in self.items:
            return True
        # "Free for children 12 and under" answers for them; what is free is the line's own.
        if self.audience and not before and after[:1] == ["for"] and _people(after):
            return True
        return bool(set(before) - _BE if visit else self.items & set(before))

    def _in_site(self, token: str) -> bool:
        """Part of the institution's own name, so harmless; never a day, a group or a tour."""
        if len(token) < 3 or token not in self.site or token in AUDIENCE | _EXTRAS_OR_SEPARATE:
            return False
        return not (_LIMITS.fullmatch(token) or _CUE.fullmatch(token) or _DAYS.fullmatch(token))

    def _harmless(self, clause: str) -> bool:
        tokens = _tokens(_PLAIN_PHRASES.sub(" ", clause))
        words = {t for t in tokens if not t[0].isdigit() and t[0] not in "$\u20ac\u00a3"}
        if not words <= self.allowed | _ASIDE | _EXTRAS | AUDIENCE.keys():
            return False
        if _MONEY.search(clause):
            return not self.priced(clause)
        if _people(tokens) - self.audience:
            return False
        waived = bool(words & {"not", "no"})
        if waived or not words & _NEEDED:
            return waived == bool(words & _NEEDED)
        return bool(words & {"reservation", "reservations"})  # free, but book ahead
