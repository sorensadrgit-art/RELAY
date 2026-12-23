"""Detect credentials and identity records in request text (spec M04). Pattern
checks only; a miss is possible and the product never claims otherwise. Callers
reject the request and must not echo or log the matched value."""

import re

_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_SECRETS = re.compile(
    r"AKIA[0-9A-Z]{16}"
    r"|sk-[A-Za-z0-9_-]{20,}"
    r"|ghp_[A-Za-z0-9]{36}"
    r"|xox[abp]-[A-Za-z0-9-]+"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b(?i:password)\s*[:=]\s*\S{6,}"
)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def detect(text: str) -> list[str]:
    kinds: set[str] = set()
    if _SSN.search(text):
        kinds.add("ssn")
    for m in _CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and _luhn(digits):
            kinds.add("card")
    if _SECRETS.search(text):
        kinds.add("secret")
    return sorted(kinds)


class SensitiveContent(ValueError):
    def __init__(self, kinds: list[str]) -> None:
        super().__init__("sensitive content: " + ", ".join(kinds))
        self.kinds = kinds


def reject_sensitive(value: str) -> str:
    """Pydantic field validator: raises SensitiveContent, which the API renders as
    422 SENSITIVE_CONTENT without the value."""
    if kinds := detect(value):
        raise SensitiveContent(kinds)
    return value
