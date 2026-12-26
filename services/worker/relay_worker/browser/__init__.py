"""Gated read-only browser path (spec M08). The visit runs in a child process
with a scrubbed environment; Chromium can resolve only the pinned host and the
route guard aborts anything that is not a GET to it. Page text comes back as data
and is never logged."""

import asyncio
import hashlib
import json
import os
import sys
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from relay_api.settings import Settings
from relay_worker.adapters.fetch import AGENT, BUSY, USER_AGENT
from relay_worker.adapters.site_rules import SiteRules
from relay_worker.policy import UrlPolicy

STOP_CODES = ("BROWSER_LOGIN", "BROWSER_CAPTCHA", "BROWSER_PAYMENT")
_KEEP = frozenset(
    {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "PLAYWRIGHT_BROWSERS_PATH"}
)


def child_env(env: Mapping[str, str]) -> dict[str, str]:
    """Only what Chromium needs to start: no RELAY_* flags, DB URLs, tokens or keys."""
    return {k: v for k, v in env.items() if k.upper() in _KEEP}


def resolver_rules(host: str, pinned: str) -> str:
    """Chromium resolves the pinned host to its policy-checked address and nothing else."""
    return f"MAP {host} {pinned}, MAP * ~NOTFOUND"


def classify_signals(password_fields: int, captcha_markers: int, card_fields: int) -> str | None:
    if password_fields:
        return "BROWSER_LOGIN"
    if captcha_markers:
        return "BROWSER_CAPTCHA"
    if card_fields:
        return "BROWSER_PAYMENT"
    return None


CHILD_GRACE_S = 5.0  # time the child gets past its own deadline before it is killed
Spawn = Callable[[dict[str, Any], dict[str, str], float], Awaitable[dict[str, Any]]]


class BrowserStop(Exception):
    """The page needs a human (login, CAPTCHA, payment): the task stops BLOCKED."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class BrowserDenied(Exception):
    """The visit could not be completed safely; the task keeps the fetch text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class BrowserResult:
    url_final: str
    status: int
    title: str
    text: str
    links: list[str]
    retrieved_at: datetime
    sha256: str


async def run_child_process(
    request: dict[str, Any], env: dict[str, str], timeout_s: float
) -> dict[str, Any]:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "relay_worker.browser.runner",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=env,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(json.dumps(request).encode()), timeout_s)
    except (TimeoutError, asyncio.CancelledError):
        proc.kill()
        await proc.wait()
        raise
    if proc.returncode != 0 or not out:
        raise BrowserDenied("BROWSER_FAILED")
    try:
        result: dict[str, Any] = json.loads(out)
    except ValueError as exc:
        raise BrowserDenied("BROWSER_FAILED") from exc
    return result


class BrowserAdapter:
    def __init__(
        self,
        settings: Settings,
        url_policy: UrlPolicy,
        spawn: Spawn = run_child_process,
        rules: SiteRules | None = None,
    ) -> None:
        self._s = settings
        self._policy = url_policy
        self._spawn = spawn
        self._rules = rules

    async def visit(self, url: str, *, deadline_s: float, cancel: asyncio.Event) -> BrowserResult:
        target = await self._policy.resolve_and_check(url)  # PolicyDenied propagates
        if self._rules is not None and self._rules.paused(target.host):
            raise BrowserDenied("FETCH_BACKOFF")
        pinned = f"[{target.ip}]" if ":" in target.ip else target.ip
        budget = max(min(deadline_s, self._s.browser_time_s), 0)
        deadline_ms = int(budget * 1000)
        if deadline_ms <= 0:  # Playwright reads 0 as "no timeout"
            raise BrowserDenied("BROWSER_TIMEOUT")
        request = {
            "url": url,
            "host": target.host,
            "pinned": pinned,
            "deadline_ms": deadline_ms,
            "executable": self._s.browser_executable,
            "agent": AGENT,
            "user_agent": USER_AGENT,
            # The fetch before this visit has read them. Every request of the page is checked.
            "robots": self._rules.texts(target.host) if self._rules is not None else None,
            "port": target.port,
        }
        job = asyncio.ensure_future(
            self._spawn(request, child_env(os.environ), budget + CHILD_GRACE_S)
        )
        waiter = asyncio.ensure_future(cancel.wait())
        try:
            await asyncio.wait(
                {job, waiter}, timeout=budget + CHILD_GRACE_S, return_when=asyncio.FIRST_COMPLETED
            )
            if not job.done():
                job.cancel()
                with suppress(asyncio.CancelledError):
                    await job
                raise BrowserDenied("BROWSER_CANCELLED" if waiter.done() else "BROWSER_TIMEOUT")
            result = job.result()
        finally:
            waiter.cancel()
        if self._rules is not None:
            for retry_after in result.get("busy") or []:
                self._rules.busy(target.host, str(retry_after))
        if result.get("status") in BUSY:  # the page itself: an error text, not its content
            raise BrowserDenied("FETCH_BACKOFF")
        if not result.get("ok"):
            raise BrowserDenied(str(result.get("code") or "BROWSER_FAILED"))
        try:
            text = str(result["text"])
            signals = result["signals"]
            counts = tuple(
                int(signals[k]) for k in ("password_fields", "captcha_markers", "card_fields")
            )
            rendered = BrowserResult(
                url_final=str(result["url_final"]),
                status=int(result["status"]),
                title=str(result["title"]),
                text=text,
                links=[str(link) for link in result["links"]],
                retrieved_at=datetime.now(UTC),
                sha256=hashlib.sha256(text.encode()).hexdigest(),
            )
        except (KeyError, TypeError, ValueError) as exc:  # a child that printed garbage
            raise BrowserDenied("BROWSER_FAILED") from exc
        # A login form or CAPTCHA badge on a content-rich page is a widget; a wall has
        # nothing else to show.
        code = classify_signals(*counts)
        if code is not None and len(text) < self._s.browser_min_text_chars:
            raise BrowserStop(code)
        return rendered
