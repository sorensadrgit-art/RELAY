"""Fetch-only web access. Every hop goes through UrlPolicy, which pins the IP:
we connect to that IP and send the real host in Host and SNI, so DNS rebinding
cannot redirect the connection. Redirects are followed manually (each re-checked),
the body is streamed and cut at max_bytes, and only text types are accepted.
With `rules`, each hop is first checked against the site's robots.txt and pauses."""

import asyncio
import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from urllib.parse import urljoin

import httpx

from relay_worker.policy import UrlPolicy

if TYPE_CHECKING:
    from relay_worker.adapters.site_rules import SiteRules

AGENT = "RELAYBot"  # the name robots.txt files use; docs/BOT.md
USER_AGENT = f"{AGENT}/0.1 (+https://github.com/sorensadrgit-art/RELAY/blob/main/docs/BOT.md)"
ALLOWED_TYPES = frozenset({"text/html", "text/plain", "application/xhtml+xml"})
_REDIRECTS = {301, 302, 303, 307, 308}
BUSY = frozenset({429, 503})


class FetchError(Exception):
    def __init__(self, code: str, detail: str = "", retry_after: str | None = None) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
        self.retry_after = retry_after


@dataclass(frozen=True)
class FetchResult:
    url_final: str
    status: int
    content_type: str
    body: bytes
    sha256: str
    retrieved_at: datetime
    hops: list[str]
    charset: str | None = None  # as the server labels it


def _charset(content_type: str) -> str | None:
    found = re.search(r"(?i)\bcharset\s*=\s*[\"']?([\w.:-]+)", content_type)
    return found[1].lower() if found else None


async def safe_public_fetch(
    url: str,
    policy: UrlPolicy,
    *,
    timeout_s: float = 15,
    max_bytes: int = 5_000_000,
    max_redirects: int = 5,
    types: frozenset[str] | None = ALLOWED_TYPES,
    rules: "SiteRules | None" = None,
    cancel: asyncio.Event | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FetchResult:
    hops: list[str] = []
    current = url
    try:
        async with httpx.AsyncClient(
            transport=transport, follow_redirects=False, timeout=timeout_s, trust_env=False
        ) as client:
            while True:
                if cancel is not None and cancel.is_set():
                    raise FetchError("FETCH_CANCELLED")
                target = await policy.resolve_and_check(current)
                if rules is not None:
                    await rules.check(current, target, policy, transport)
                hops.append(current)
                pinned = httpx.URL(current).copy_with(host=target.ip)
                headers = {
                    "Host": target.authority,
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
                    "Accept-Language": "en-US",
                }
                async with client.stream(
                    "GET", pinned, headers=headers, extensions={"sni_hostname": target.host}
                ) as response:
                    if response.status_code in _REDIRECTS:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("FETCH_BAD_REDIRECT", "redirect without Location")
                        if len(hops) > max_redirects:
                            raise FetchError("FETCH_TOO_MANY_REDIRECTS", f"> {max_redirects}")
                        current = urljoin(current, location)
                        continue
                    if response.status_code >= 400:
                        retry_after = response.headers.get("retry-after")
                        if rules is not None and response.status_code in BUSY:
                            rules.busy(target.host, retry_after)
                        raise FetchError(
                            "FETCH_HTTP_STATUS", str(response.status_code), retry_after
                        )
                    content_type = (
                        response.headers.get("content-type", "").split(";")[0].strip().lower()
                    )
                    if types is not None and content_type not in types:
                        raise FetchError("FETCH_UNSUPPORTED_TYPE", content_type or "missing")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if cancel is not None and cancel.is_set():
                            raise FetchError("FETCH_CANCELLED")
                        body += chunk
                        if len(body) > max_bytes:
                            raise FetchError("FETCH_TOO_LARGE", f"> {max_bytes} bytes")
                    return FetchResult(
                        url_final=current,
                        status=response.status_code,
                        content_type=content_type,
                        body=bytes(body),
                        sha256=hashlib.sha256(body).hexdigest(),
                        retrieved_at=datetime.now(UTC),
                        hops=hops,
                        charset=_charset(response.headers.get("content-type", "")),
                    )
    except httpx.HTTPError as exc:  # unreachable, reset, timed out: skip the page
        raise FetchError("FETCH_TRANSPORT", type(exc).__name__) from exc
