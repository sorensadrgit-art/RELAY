"""Browser child process. Reads one JSON request on stdin, prints one JSON result on
stdout, nothing else. This module imports only playwright, protego and the standard library;
`python -m` also runs the package __init__, which imports relay_api.settings but
never instantiates it, and the parent scrubs the environment, so the process holds
no RELAY settings, database access or secrets. The page is read, never acted on: no
click, fill, type, press or file input anywhere in this file."""

import asyncio
import json
import sys
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, Request, Response, Route, WebSocketRoute, async_playwright
from protego import Protego

CAPTCHA = (
    "iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], "
    ".g-recaptcha, .h-captcha, .cf-turnstile"
)
CARD = "input[autocomplete='cc-number']:visible, input[name*='card' i][name*='number' i]:visible"
LOGIN_FIELD = "input[type='password']:visible"  # a hidden login dropdown is a widget, not a wall
MAX_TEXT = 5_000_000  # mirrors safe_public_fetch max_bytes
MAX_LINKS = 5_000
DEFAULT_PORTS = {80, 443}
SETTLE_MS = 300  # let page scripts fire their requests so the guard can count them


def _rules(host: str, pinned: str) -> str:  # mirrors relay_worker.browser.resolver_rules
    return f"MAP {host} {pinned}, MAP * ~NOTFOUND"


# A new window's first request can leave before the route guard attaches to it, so no page gets
# to open one. Runs in every frame before the page's own scripts.
NO_NEW_WINDOWS = """
Object.defineProperty(window, 'open', {value: () => null});
const inPlace = (form) => {
  if (form.method === 'post' || form.target) return;
  submit.call(form);
};
const submit = HTMLFormElement.prototype.submit;
Object.defineProperty(HTMLFormElement.prototype, 'submit', {value() { inPlace(this); }});
window.addEventListener('submit', (e) => {
  const button = e.submitter;
  const target = e.target.target || (button && button.formTarget);
  if (e.target.method === 'post' || target) { e.preventDefault(); e.stopImmediatePropagation(); }
}, true);
"""


async def _drop_socket(ws: WebSocketRoute) -> None:
    await ws.close()  # a socket is a write channel, never a read-only GET


def _close_popup(page: Page) -> None:
    asyncio.ensure_future(page.close())


class _SiteRules:
    """What the parent knows of the site's robots.txt, by scheme. None: not to be checked."""

    def __init__(self, texts: dict[str, str] | None, agent: str) -> None:
        self._known = {k: Protego.parse(v) for k, v in texts.items()} if texts is not None else None
        self._agent = agent

    def allow(self, url: str) -> bool:
        if self._known is None:
            return True
        rules = self._known.get(urlsplit(url).scheme)
        return rules is not None and rules.can_fetch(url, self._agent)


async def visit(req: dict[str, Any], busy: set[str]) -> dict[str, Any]:
    """Puts into `busy` the Retry-After of every 429 or 503 from the host ("" without one)."""
    host: str = req["host"]
    robots = _SiteRules(req.get("robots"), req.get("agent", ""))
    port: int = req["port"]
    ports = DEFAULT_PORTS if port in DEFAULT_PORTS else {port}  # http->https upgrade only
    blocked = 0
    blocked_navigation = kept_out = False

    def allowed(url: str) -> bool:
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or u.hostname != host:
            return False
        return (u.port or (443 if u.scheme == "https" else 80)) in ports

    async def guard(route: Route, request: Request) -> None:
        nonlocal blocked, blocked_navigation, kept_out
        if request.method != "GET" or not allowed(request.url):
            blocked += 1
            blocked_navigation |= request.is_navigation_request()
            await route.abort()
            return
        if not robots.allow(request.url):
            blocked += 1
            kept_out |= request.is_navigation_request()
            await route.abort()
            return
        if busy:  # the host said 429 or 503 a moment ago
            blocked += 1
            await route.abort()
            return
        await route.continue_()

    def note(response: Response) -> None:
        if response.status in (429, 503) and urlsplit(response.url).hostname == host:
            busy.add(response.headers.get("retry-after", ""))

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=req.get("executable") or None,
            headless=True,
            args=[
                f"--host-resolver-rules={_rules(host, req['pinned'])}",
            ],
        )
        try:
            context = await browser.new_context(
                accept_downloads=False, service_workers="block", user_agent=req.get("user_agent")
            )
            # Guards live on the context: a popup is a new Page and would skip a page route.
            await context.route("**/*", guard)
            await context.route_web_socket("**", _drop_socket)
            await context.add_init_script(NO_NEW_WINDOWS)
            page = await context.new_page()
            context.on("page", _close_popup)
            context.on("response", note)
            try:
                response = await page.goto(
                    req["url"], wait_until="load", timeout=req["deadline_ms"]
                )
            except PlaywrightError as exc:
                if kept_out:
                    return {"ok": False, "code": "BROWSER_ROBOTS"}
                # A redirect is followed inside Chromium before the guard sees it; only the
                # pinned host resolves, so an unresolved name is an egress attempt too.
                egress = blocked_navigation or "ERR_NAME_NOT_RESOLVED" in exc.message
                code = "BROWSER_EGRESS_DENIED" if egress else "BROWSER_FAILED"
                return {"ok": False, "code": code, "detail": exc.message.splitlines()[0][:120]}
            await page.wait_for_timeout(SETTLE_MS)
            if not robots.allow(page.url):  # a redirect, followed before the guard could see it
                return {"ok": False, "code": "BROWSER_ROBOTS"}

            async def count(selector: str) -> int:
                # Same-host frames count too: a login wall inside an iframe is this page's wall.
                frames = [f for f in page.frames if urlsplit(f.url).hostname == host]
                return sum([await f.locator(selector).count() for f in frames])

            return {
                "ok": True,
                "url_final": page.url,
                "status": response.status if response else 0,
                "title": await page.title(),
                "text": (await page.inner_text("body"))[:MAX_TEXT],
                "links": (
                    await page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
                )[:MAX_LINKS],
                "signals": {
                    "password_fields": await count(LOGIN_FIELD),
                    "captcha_markers": await count(CAPTCHA),
                    "card_fields": await count(CARD),
                },
                "blocked": blocked,
            }
        finally:
            await browser.close()


def main() -> None:
    req = json.loads(sys.stdin.read())
    busy: set[str] = set()  # filled even when the visit fails halfway
    try:
        result = asyncio.run(visit(req, busy))
    except Exception as exc:  # noqa: BLE001  the parent needs a code, not a traceback
        result = {"ok": False, "code": "BROWSER_FAILED", "detail": type(exc).__name__}
    sys.stdout.write(json.dumps({**result, "busy": sorted(busy)}))


if __name__ == "__main__":
    main()
