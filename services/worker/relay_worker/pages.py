"""What an address says about a page: whether it is worth reading, and whether it is a current
page. A press release keeps the price of its day, and a page for groups has the groups' price;
both were read as today's price for everyone in the live runs."""

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

PLAIN, SPECIAL, OLD = range(3)
_OLD = frozenset(
    "press news newsroom archive archives archived blog blogs podcast podcasts release releases "
    "letters notices annex legacy".split()
)
_SPECIAL = frozenset(
    "group groups offer offers discount discounts event events calendar exhibition exhibitions "
    "job jobs career careers school schools".split()
)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_DOCUMENT = re.compile(r"\.(?:pdf|docx?|xlsx?|pptx?|zip|jpe?g|png|gif|mp[34])$", re.IGNORECASE)
TRACKING = re.compile(r"(?:utm_\w+|gclid|fbclid|msclkid|msockid)(?:=|$)", re.IGNORECASE)


def page_rank(url: str, year: int, field: str = "") -> int:
    """PLAIN, SPECIAL (for some visitors or days) or OLD (written at one time and kept). A word
    the field itself uses is what was asked for: group_fee is answered by /groups."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").split(".")
    except ValueError:
        return PLAIN
    asked = set(field.lower().split("_"))
    asked |= {f"{word}s" for word in asked}
    # The site's own name is not a word about the page: pressmuseum.org, press.org.
    words = {*host[:-2], *re.findall(r"[a-z]+", parts.path.lower())} - asked
    if words & _OLD or any(int(y) < year for y in _YEAR.findall(parts.path)):
        return OLD
    return SPECIAL if words & _SPECIAL else PLAIN


def _key(url: str) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    query = "&".join(p for p in parts.query.split("&") if p and not TRACKING.match(p))
    return f"{host}{parts.path.rstrip('/').lower()}?{query}"


def worth_reading(urls: Iterable[str], year: int) -> list[str]:
    """Each page once and no document files, which RELAY cannot read; in the order the search
    gave them, but pages for some visitors later and old ones last."""
    kept: dict[str, str] = {}
    for url in urls:
        try:
            if not _DOCUMENT.search(urlsplit(url).path):
                kept.setdefault(_key(url), url)
        except ValueError:
            continue
    return sorted(kept.values(), key=lambda url: page_rank(url, year))
