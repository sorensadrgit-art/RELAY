"""What a site asks of automated readers: robots.txt (RFC 9309) before every page and every
redirect, and a pause after 429 or 503. Kept in memory, per worker process.

robots.txt that answers 4xx means there are no rules; one that cannot be reached (5xx, no
connection) means keep out. A pause covers the whole host and ends when the site said it does."""

import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from protego import Protego

from relay_worker.adapters.fetch import AGENT, BUSY, FetchError, safe_public_fetch
from relay_worker.policy import PolicyDenied, ResolvedTarget, UrlPolicy

RULES_TTL_S = 3600  # RFC 9309 allows up to a day
PAUSE_S = 60
MAX_PAUSE_S = 86_400
MAX_SITES = 1000
_now = time.monotonic

KEEP_OUT = "User-agent: *\nDisallow: /"
NO_RULES = ""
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


@dataclass(frozen=True)
class _Known:
    until: float
    text: str
    rules: Protego


class Pauses:
    """Hosts that answered 429 or 503, and until when to leave them alone."""

    def __init__(self) -> None:
        self._until: dict[str, float] = {}

    def busy(self, host: str, retry_after: str | None) -> None:
        until = _now() + _pause_s(retry_after)
        _remember(self._until, host, max(until, self._until.get(host, 0)))

    def paused(self, host: str) -> bool:
        return _now() < self._until.get(host, 0)

    async def check(self, _url: str, target: ResolvedTarget, *_: Any) -> None:
        if self.paused(target.host):
            raise FetchError("FETCH_BACKOFF")


class SiteRules:
    """Sites are told apart by the host name UrlPolicy settled on, so that another spelling of the
    same address (a port, a trailing dot, capitals) meets the same rules and the same pause."""

    def __init__(self) -> None:
        self._rules: dict[str, _Known] = {}  # by scheme and host
        self._pauses = Pauses()

    def busy(self, host: str, retry_after: str | None) -> None:
        self._pauses.busy(host, retry_after)

    def paused(self, host: str) -> bool:
        return self._pauses.paused(host)

    def texts(self, host: str) -> dict[str, str]:
        """robots.txt as last read, by scheme: for the browser, which decides in its own process."""
        known = {scheme: self._rules.get(f"{scheme}://{host}") for scheme in ("http", "https")}
        return {scheme: k.text for scheme, k in known.items() if k is not None}

    async def check(
        self,
        url: str,
        target: ResolvedTarget,
        policy: UrlPolicy,
        transport: httpx.AsyncBaseTransport | None,
    ) -> None:
        await self._pauses.check(url, target)
        site = f"{target.scheme}://{target.host}"  # UrlPolicy allows the usual ports only
        known = self._rules.get(site)
        if known is None or _now() >= known.until:
            robots_txt = f"{target.scheme}://{target.authority}/robots.txt"
            ttl, text = await self._read(robots_txt, policy, transport)
            await self._pauses.check(url, target)  # robots.txt itself may have said 429 or 503
            known = _Known(_now() + ttl, text, Protego.parse(text))
            _remember(self._rules, site, known)
        if not known.rules.can_fetch(url, AGENT):
            raise FetchError("FETCH_ROBOTS")

    async def _read(
        self, url: str, policy: UrlPolicy, transport: httpx.AsyncBaseTransport | None
    ) -> tuple[float, str]:
        try:
            page = await safe_public_fetch(
                url, policy, timeout_s=5, types=None, rules=self._pauses, transport=transport
            )
        except FetchError as exc:
            status = int(exc.detail) if exc.code == "FETCH_HTTP_STATUS" else 0
            none = 400 <= status < 500 and status not in BUSY
            if none or exc.code == "FETCH_TOO_MANY_REDIRECTS":
                return RULES_TTL_S, NO_RULES
            return PAUSE_S, KEEP_OUT
        except PolicyDenied:  # robots.txt leads to an address RELAY may not open
            return PAUSE_S, KEEP_OUT
        body = page.body.decode("utf-8-sig", errors="replace")
        return RULES_TTL_S, _VERSION.sub(r"\1", body)
