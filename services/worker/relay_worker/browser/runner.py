"""Browser child process. Reads one JSON request on stdin, prints one JSON result on
stdout, nothing else. Imports only playwright and the standard library so the
process carries no RELAY settings, database access or secrets. The page is read,
never acted on: no click, fill, type, press or file input anywhere in this file."""

import asyncio
import json
import sys
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Request, Route, async_playwright

CAPTCHA = (
    "iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], "
    ".g-recaptcha, .h-captcha, .cf-turnstile"
)
CARD = "input[autocomplete='cc-number'], input[name*='card' i][name*='number' i]"
SETTLE_MS = 300  # let page scripts fire their requests so the guard can count them


def _rules(host: str, pinned: str) -> str:  # mirrors relay_worker.browser.resolver_rules
    return f"MAP {host} {pinned}, MAP * ~NOTFOUND"


async def visit(req: dict[str, Any]) -> dict[str, Any]:
    host: str = req["host"]
    blocked = 0
    blocked_navigation = False

    async def guard(route: Route, request: Request) -> None:
        nonlocal blocked, blocked_navigation
        if request.method != "GET" or urlsplit(request.url).hostname != host:
            blocked += 1
            blocked_navigation |= request.is_navigation_request()
            await route.abort()
            return
        await route.continue_()

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=req.get("executable") or None,
            headless=True,
            args=[f"--host-resolver-rules={_rules(host, req['pinned'])}"],
        )
        try:
            context = await browser.new_context(accept_downloads=False, service_workers="block")
            page = await context.new_page()
            await page.route("**/*", guard)
            try:
                response = await page.goto(
                    req["url"], wait_until="load", timeout=req["deadline_ms"]
                )
            except PlaywrightError as exc:
                # A redirect is followed inside Chromium before the guard sees it; only the
                # pinned host resolves, so an unresolved name is an egress attempt too.
                egress = blocked_navigation or "ERR_NAME_NOT_RESOLVED" in exc.message
                code = "BROWSER_EGRESS_DENIED" if egress else "BROWSER_FAILED"
                return {"ok": False, "code": code, "detail": exc.message.splitlines()[0][:120]}
            await page.wait_for_timeout(SETTLE_MS)
            return {
                "ok": True,
                "url_final": page.url,
                "status": response.status if response else 0,
                "title": await page.title(),
                "text": await page.inner_text("body"),
                "links": await page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)"),
                "signals": {
                    "password_fields": await page.locator("input[type='password']").count(),
                    "captcha_markers": await page.locator(CAPTCHA).count(),
                    "card_fields": await page.locator(CARD).count(),
                },
                "blocked": blocked,
            }
        finally:
            await browser.close()


def main() -> None:
    req = json.loads(sys.stdin.read())
    try:
        result = asyncio.run(visit(req))
    except Exception as exc:  # noqa: BLE001  the parent needs a code, not a traceback
        result = {"ok": False, "code": "BROWSER_FAILED", "detail": type(exc).__name__}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
