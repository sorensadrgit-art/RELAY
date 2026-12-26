"""What a site asks of automated readers: robots.txt (RFC 9309) before every page and every
redirect, and a pause after 429 or 503. Kept in memory, per worker process.

robots.txt that answers 4xx means there are no rules; one that cannot be reached (5xx, no
connection) means keep out. A pause covers the whole host and ends when the site said it does."""

import re
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from protego import Protego

from relay_worker.adapters.fetch import AGENT, BUSY, FetchError, safe_public_fetch
from relay_worker.policy import PolicyDenied, UrlPolicy

RULES_TTL_S = 3600  # RFC 9309 allows up to a day
PAUSE_S = 60
MAX_PAUSE_S = 86_400
MAX_SITES = 1000
_now = time.monotonic

KEEP_OUT = Protego.parse("User-agent: *\nDisallow: /")
NO_RULES = Protego.parse("")
# "RELAYBot/0.1", copied from a server log, means RELAYBot; the parser takes only the name.
_VERSION = re.compile(r"(?im)^([ \t]*user-agent[ \t]*:[ \t]*[\w-]+)/.*$")


def _pause_s(retry_after: str | None) -> float:
    asked = (retry_after or "").strip()
    try:
        wait = (
            float(asked)
            if asked.isdecimal()
            else (parsedate_to_datetime(asked) - datetime.now(UTC)).total_seconds()
        )
    except (TypeError, ValueError, OverflowError):  # absent, or neither seconds nor a date
        wait = 0
    return min(max(wait, PAUSE_S), MAX_PAUSE_S)


def _remember(where: dict[str, Any], site: str, what: Any) -> None:
    where.pop(site, None)
    where[site] = what
    while len(where) > MAX_SITES:
        del where[next(iter(where))]


class SiteRules:
    def __init__(self) -> None:
        self._rules: dict[str, tuple[float, Protego]] = {}  # by scheme and host
        self._paused: dict[str, float] = {}  # by host

    def busy(self, url: str, retry_after: str | None) -> None:
        _remember(self._paused, urlsplit(url).netloc.lower(), _now() + _pause_s(retry_after))

    def _raise_if_paused(self, url: str) -> None:
        if _now() < self._paused.get(urlsplit(url).netloc.lower(), 0):
            raise FetchError("FETCH_BACKOFF")

    async def check(
        self, url: str, policy: UrlPolicy, transport: httpx.AsyncBaseTransport | None
    ) -> None:
        self._raise_if_paused(url)
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}".lower()
        until, rules = self._rules.get(origin, (0.0, None))
        if rules is None or _now() >= until:
            ttl, rules = await self._read(f"{origin}/robots.txt", policy, transport)
            self._raise_if_paused(url)  # robots.txt itself may have answered 429 or 503
            _remember(self._rules, origin, (_now() + ttl, rules))
        if not rules.can_fetch(url, AGENT):
            raise FetchError("FETCH_ROBOTS")

    async def _read(
        self, url: str, policy: UrlPolicy, transport: httpx.AsyncBaseTransport | None
    ) -> tuple[float, Protego]:
        try:
            page = await safe_public_fetch(
                url, policy, timeout_s=5, types=None, transport=transport
            )
        except FetchError as exc:
            status = int(exc.detail) if exc.code == "FETCH_HTTP_STATUS" else 0
            if status in BUSY:
                self.busy(url, exc.retry_after)
            elif 400 <= status < 500 or exc.code == "FETCH_TOO_MANY_REDIRECTS":
                return RULES_TTL_S, NO_RULES
            return PAUSE_S, KEEP_OUT
        except PolicyDenied:  # robots.txt leads to an address RELAY may not open
            return PAUSE_S, KEEP_OUT
        body = page.body.decode("utf-8-sig", errors="replace")
        return RULES_TTL_S, Protego.parse(_VERSION.sub(r"\1", body))
