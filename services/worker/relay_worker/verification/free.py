"""Does the page say that the fee a field names is free? (owner decision, 2026-12-25)

"Free" counts as a price of zero only when the text ties it to that same fee, for everyone it
names and without a condition. The clause that says so must consist entirely of words known to
be harmless: one unknown word ("Sundays", "pass", "shop") and it does not count. Looking for
words that restrict instead would miss the next phrasing nobody thought of. A missed "free"
costs one answer; a wrong one is a false VERIFIED."""

import re


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


FREE_VALUE = re.compile(
    r"(?:(?:admission|entry|entrance) )?free(?: (?:admission|entry|entrance|of charge))?"
)
_ADMISSION = _words("admission admissions admittance entry entrance ticket tickets")
_EXTRAS = _words(
    "shipping delivery trial trials cancel cancellation cancellations refund refunds return "
    "returns parking wifi internet shuttle shuttles"
)
FREE_EXTRA = re.compile(rf"\b(?:{'|'.join(sorted(_EXTRAS))}|wi-fi)\b", re.IGNORECASE)
_AUDIENCE = {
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
_BE = _words("is are be remains always completely absolutely totally entirely")
# Harmless anywhere in the clause.
_PLAIN = _words(
    "free the our all general regular standard basic museum park gallery zoo library memorial "
    "monument to at for of fee fees price prices cost costs everyone everybody visitors guests "
    "enjoy it and"
)
_PLAIN_PHRASES = re.compile(
    r"\b(?:every day|each day|all day|all year(?:[ -]round)?|year[ -]round|daily|of charge"
    r"|open to (?:the public|all|everyone)|(?:to|for) the public"
    r"|(?:we|(?:the )?museum) (?:always )?offers?)\b"
)
_FREE_TO_VISIT = re.compile(r"\bfree to (?:visit|enter|attend)\b")
_AGE_WORDS = _words("under over and ages age aged years old up younger older")
# Sold apart from admission: a sentence made of these and plain words prices only them.
_SEPARATE = _words(
    "special exhibition exhibitions exhibit exhibits tour tours guided audio guide guides film "
    "films imax planetarium"
)
# Harmless in another clause of the same sentence: "donations welcome", "tickets not required".
_ASIDE = _words(
    "a an donation donations welcome appreciated suggested accepted encouraged recommended "
    "reservation reservations timed advance not required needed necessary"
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
_ONLY = re.compile(r"\b(?:only|except\w*|exclud\w*|unless|not apply)\b")
_FREE_START = re.compile(r"\s*free(?![\w-])", re.IGNORECASE)
_FOOTNOTE = re.compile(r"\S[*\u2020\u2021\u00b9\u00b2\u00b3]")
_MONEY = re.compile(r"[$\u20ac\u00a3]\s?\d")
_ZERO = re.compile(r"[$\u20ac\u00a3]\s?0(?:\.00?)?(?![.,]?\d)")
_URL = re.compile(r"(?:https?://|www\.)\S+")
_SENTENCE = re.compile(r"(?:[^.;!?\n]|\.(?=\d))+[.;!?]?")  # keeps its end mark
_CLAUSE = re.compile(r",(?!\d)|\b(?:but|while|although|though|plus)\b")


def means_free(field: str, value: str) -> bool:
    """The claimed value itself: "free", "$0" or "Admission is free", and nothing else."""
    text = re.sub(r"\s+", " ", value).strip().rstrip(".!").lower()
    return bool(FREE_VALUE.fullmatch(text) or _ZERO.fullmatch(text)) or says_free(field, value)


def quoted_free(field: str, excerpt: str, document: str) -> bool:
    """The excerpt says it, and still does with what surrounds it on the page: the model picks
    the quote, and "Admission is free" may go on "for members", there or on the next line."""
    if not says_free(field, excerpt):
        return False
    at = document.find(excerpt)
    while at >= 0:
        if says_free(field, _surroundings(document, at, at + len(excerpt))):
            return True
        at = document.find(excerpt, at + 1)
    return False


def _surroundings(document: str, start: int, end: int) -> str:
    first = document.rfind("\n", 0, start) + 1
    last = document.find("\n", end)
    last = len(document) if last < 0 else last
    lines = [document[first:last]]
    after = [line for line in document[last:].split("\n")[:4] if line.strip()]
    if after and (_CONTINUES.match(after[0]) or _ONLY.search(after[0].lower())):
        lines.append(after[0])
    before = [line for line in document[:first].split("\n")[-4:] if line.strip()]
    if before and (lines[0].lstrip()[:1].islower() or _heads_a_limit(before[-1])):
        lines.insert(0, before[-1])
    return "\n".join(lines)


def _heads_a_limit(line: str) -> bool:
    """A short heading that limits what follows it: "On Sundays", "Members"."""
    tokens = _tokens(line.lower())
    limited = _LIMITS.search(line.lower()) or any(t in _AUDIENCE for t in tokens)
    return len(tokens) <= 4 and bool(limited) and not _MONEY.search(line)


def says_free(field: str, excerpt: str) -> bool:
    """Some sentence says it, and nothing beside it ties "free" to the fee conditionally or
    names another price for it."""
    words = {w for w in field.lower().split("_") if w}
    if words & _EXTRAS:
        return False
    fee = _Fee(words)
    text = _ZERO.sub(" Free ", _URL.sub(" weblink ", excerpt))
    found = False
    for line in _join_lines(text, fee).split("\n"):
        for sentence in _SENTENCE.findall(line):
            verdict = fee.verdict(sentence)
            if verdict is False or (verdict and _FOOTNOTE.search(line)):
                return False
            if verdict is None and (fee.priced(sentence) or (found and _ONLY.search(sentence))):
                return False
            found = found or verdict is True
    return found


def _join_lines(text: str, fee: "_Fee") -> str:
    """One statement can span lines: a label and its cell, or a line and its condition."""
    joined: list[str] = []
    for line in (raw.strip() for raw in text.split("\n") if raw.strip()):
        previous = joined[-1] if joined else ""
        if previous and previous[-1] not in ".;!?":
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
    return {_AUDIENCE[t] for t in tokens if t in _AUDIENCE}


class _Fee:
    """Which fee a field names: what must be free, for whom, and the words that may say so."""

    def __init__(self, words: set[str]) -> None:
        self.audience = {_AUDIENCE[w] for w in words if w in _AUDIENCE}
        self.ages = {w for w in words if w.isdigit()}
        age_words = _AGE_WORDS if self.ages else frozenset()
        self.named = words - _AUDIENCE.keys() - _NEUTRAL - _ADMISSION - self.ages - age_words
        admission = not self.named or bool(words & _ADMISSION)
        people = {w for w, group in _AUDIENCE.items() if group in self.audience}
        self.items = set(_ADMISSION | people) if admission else set(self.named)
        self.allowed = _PLAIN | _BE | self.items | self.named | people | self.ages | age_words

    def verdict(self, sentence: str) -> bool | None:
        """True: it is free. False: the fee and "free" are tied, but not plainly. None: neither."""
        if "|" in sentence:  # a table row: a label and one value, or it is unclear whose it is
            cells = [c for c in sentence.split("|") if c.strip()]
            clauses = [" ".join(cells)] if len(cells) <= 2 else [f"{sentence} columns"]
        else:
            clauses = [c for c in _CLAUSE.split(sentence) if c.strip()]
        found = False
        for i, clause in enumerate(clauses):
            visit = _FREE_TO_VISIT.search(clause) is not None
            tokens = _tokens(_PLAIN_PHRASES.sub(" ", _FREE_TO_VISIT.sub("free", clause)))
            if "free" not in tokens or not (visit or self.items & set(tokens)):
                continue
            if not self._plain(tokens, visit):
                if visit and not self.items & set(tokens):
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
        if set(tokens) & _EXTRAS:
            return False
        words = {t for t in tokens if not t[0].isdigit() and t[0] not in "$\u20ac\u00a3"}
        if words & _SEPARATE - self.named and words <= self.allowed | _SEPARATE:
            return False
        people = _people(tokens)
        other_age = bool(self.ages) and not self.ages & set(tokens)
        return not (self.audience and people and not people & self.audience) and not other_age

    def _plain(self, tokens: list[str], visit: bool) -> bool:
        present = set(tokens)
        if tokens.count("free") != 1 or not present <= self.allowed:
            return False
        if not self.named | self.ages <= present or _people(tokens) - self.audience:
            return False
        at = tokens.index("free")
        before, after = tokens[:at], tokens[at + 1 :]
        while after[:1] in (["general"], ["museum"]):
            after = after[1:]
        # "free admission", or the fee first: "admission is free", "the museum is free to visit".
        if after and after[0] in self.items:
            return True
        return bool(before if visit else self.items & set(before))

    def _harmless(self, clause: str) -> bool:
        tokens = _tokens(_PLAIN_PHRASES.sub(" ", clause))
        words = {t for t in tokens if not t[0].isdigit() and t[0] not in "$\u20ac\u00a3"}
        if not words <= self.allowed | _ASIDE | _EXTRAS | _AUDIENCE.keys():
            return False
        if _MONEY.search(clause):
            return not self.priced(clause)
        if _people(tokens) - self.audience:
            return False
        return bool(words & _NEEDED) == ("not" in words)
