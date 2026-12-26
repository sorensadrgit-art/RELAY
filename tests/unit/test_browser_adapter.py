import asyncio
import os
from typing import Any

import httpx
import pytest

import relay_worker.browser as browser_mod
from relay_api.settings import Settings
from relay_worker.adapters.fetch import AGENT, USER_AGENT, FetchError
from relay_worker.adapters.site_rules import SiteRules
from relay_worker.browser import BrowserAdapter, BrowserDenied, BrowserStop, child_env
from relay_worker.policy import PolicyDenied, UrlPolicy

OK = {
    "ok": True,
    "url_final": "https://a.example/p",
    "status": 200,
    "title": "T",
    "text": "Rendered text",
    "links": ["https://a.example/r"],
    "signals": {"password_fields": 0, "captcha_markers": 0, "card_fields": 0},
    "blocked": 0,
}


async def public(host: str) -> list[str]:
    return ["93.184.216.34"]


def adapter(spawn: Any, **settings: Any) -> BrowserAdapter:
    return BrowserAdapter(
        Settings(environment="test", browser_enabled=True, **settings),
        UrlPolicy(resolver=public),
        spawn=spawn,
    )


async def test_pins_the_policy_checked_address_and_scrubs_the_env() -> None:
    seen: dict[str, Any] = {}

    async def spawn(
        request: dict[str, Any], env: dict[str, str], timeout_s: float
    ) -> dict[str, Any]:
        seen.update(request=request, env=env, timeout_s=timeout_s)
        return OK

    result = await adapter(spawn, browser_executable="C:/chrome.exe").visit(
        "https://a.example/p", deadline_s=30, cancel=asyncio.Event()
    )
    assert seen["request"] == {
        "url": "https://a.example/p",
        "host": "a.example",
        "pinned": "93.184.216.34",
        "deadline_ms": 30000,
        "executable": "C:/chrome.exe",
        "agent": AGENT,
        "user_agent": USER_AGENT,
        "robots": None,
        "port": 443,
    }
    assert seen["env"] == child_env(os.environ)
    assert (result.text, result.links, result.status) == (
        "Rendered text",
        ["https://a.example/r"],
        200,
    )
    assert len(result.sha256) == 64


async def test_the_browser_gets_the_sites_rules_and_reports_a_pause() -> None:
    policy, rules, seen = UrlPolicy(resolver=public), SiteRules(), {}

    def site(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="User-agent: RELAYBot/1\nDisallow: /private")

    async def spawn(request: dict[str, Any], *_: Any) -> dict[str, Any]:
        seen.update(request)
        return {**OK, "busy": ["", "600"]}

    url = "https://a.example/p"
    target = await policy.resolve_and_check(url)
    await rules.check(url, target, policy, httpx.MockTransport(site))
    settings = Settings(environment="test", browser_enabled=True)
    browser = BrowserAdapter(settings, policy, spawn=spawn, rules=rules)
    await browser.visit(url, deadline_s=30, cancel=asyncio.Event())
    # http was never asked about, so the child may not go there.
    assert seen["robots"] == {"https": "User-agent: RELAYBot\nDisallow: /private"}
    with pytest.raises(FetchError, match="FETCH_BACKOFF"):
        await rules.check(url, target, policy, httpx.MockTransport(site))
    with pytest.raises(BrowserDenied, match="FETCH_BACKOFF"):
        await browser.visit(url, deadline_s=30, cancel=asyncio.Event())


async def test_every_pause_a_page_was_asked_for_counts() -> None:
    async def spawn(*_: Any) -> dict[str, Any]:
        return {**OK, "busy": ["100", "900", "Wed, 01 Jan 2020 00:00:00 GMT"]}

    asked: list[tuple[str, str | None]] = []
    rules = SiteRules()
    rules.busy = lambda host, after: asked.append((host, after))  # type: ignore[method-assign]
    settings = Settings(environment="test", browser_enabled=True)
    browser = BrowserAdapter(settings, UrlPolicy(resolver=public), spawn=spawn, rules=rules)
    await browser.visit("https://a.example/p", deadline_s=30, cancel=asyncio.Event())
    assert [after for _, after in asked] == ["100", "900", "Wed, 01 Jan 2020 00:00:00 GMT"]
    assert {host for host, _ in asked} == {"a.example"}


@pytest.mark.parametrize("status", [429, 503])
async def test_a_busy_page_is_not_read_as_content(status: int) -> None:
    async def spawn(*_: Any) -> dict[str, Any]:
        return {**OK, "status": status, "busy": [""]}

    with pytest.raises(BrowserDenied, match="FETCH_BACKOFF"):
        await adapter(spawn).visit("https://a.example/p", deadline_s=30, cancel=asyncio.Event())


async def test_browser_time_budget_caps_the_deadline() -> None:
    seen: dict[str, Any] = {}

    async def spawn(
        request: dict[str, Any], env: dict[str, str], timeout_s: float
    ) -> dict[str, Any]:
        seen.update(request)
        return OK

    await adapter(spawn, browser_time_s=10).visit(
        "https://a.example/", deadline_s=80, cancel=asyncio.Event()
    )
    assert seen["deadline_ms"] == 10000


async def test_private_address_is_denied_before_any_child_starts() -> None:
    async def spawn(*a: Any) -> dict[str, Any]:
        raise AssertionError("child must not start")

    with pytest.raises(PolicyDenied):
        await adapter(spawn).visit("http://10.0.0.5/", deadline_s=30, cancel=asyncio.Event())


async def test_stop_signal_raises_browser_stop() -> None:
    async def spawn(*a: Any) -> dict[str, Any]:
        return {**OK, "signals": {"password_fields": 1, "captcha_markers": 0, "card_fields": 0}}

    with pytest.raises(BrowserStop) as exc:
        await adapter(spawn).visit("https://a.example/", deadline_s=30, cancel=asyncio.Event())
    assert exc.value.code == "BROWSER_LOGIN"


async def test_child_failure_is_a_denial_with_its_code() -> None:
    async def spawn(*a: Any) -> dict[str, Any]:
        return {"ok": False, "code": "BROWSER_EGRESS_DENIED", "detail": "x"}

    with pytest.raises(BrowserDenied) as exc:
        await adapter(spawn).visit("https://a.example/", deadline_s=30, cancel=asyncio.Event())
    assert exc.value.code == "BROWSER_EGRESS_DENIED"


async def test_slow_child_is_a_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(browser_mod, "CHILD_GRACE_S", 0.05)

    async def spawn(*a: Any) -> dict[str, Any]:
        await asyncio.sleep(5)
        return OK

    with pytest.raises(BrowserDenied) as exc:
        await adapter(spawn).visit("https://a.example/", deadline_s=0.05, cancel=asyncio.Event())
    assert exc.value.code == "BROWSER_TIMEOUT"


async def test_cancel_mid_visit_stops_the_child() -> None:
    cancel = asyncio.Event()
    cancelled = asyncio.Event()

    async def spawn(*a: Any) -> dict[str, Any]:
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return OK

    asyncio.get_running_loop().call_later(0.05, cancel.set)
    with pytest.raises(BrowserDenied) as exc:
        await adapter(spawn).visit("https://a.example/", deadline_s=30, cancel=cancel)
    assert exc.value.code == "BROWSER_CANCELLED" and cancelled.is_set()


async def test_signal_on_a_content_rich_page_is_a_widget_not_a_wall() -> None:
    async def spawn(*a: Any) -> dict[str, Any]:
        return {
            **OK,
            "text": "public text " * 40,
            "signals": {"password_fields": 1, "captcha_markers": 1, "card_fields": 0},
        }

    result = await adapter(spawn).visit(
        "https://a.example/p", deadline_s=30, cancel=asyncio.Event()
    )
    assert result.text.startswith("public text")


async def test_exhausted_budget_is_a_timeout_before_any_child_starts() -> None:
    async def spawn(request: dict[str, Any], env: dict[str, str], timeout_s: float) -> Any:
        raise AssertionError("a child must not start with no time left")

    with pytest.raises(BrowserDenied) as exc:
        await adapter(spawn).visit("https://a.example/", deadline_s=0, cancel=asyncio.Event())
    assert exc.value.code == "BROWSER_TIMEOUT"


async def test_malformed_child_result_is_a_browser_failure() -> None:
    async def spawn(request: dict[str, Any], env: dict[str, str], timeout_s: float) -> Any:
        return {"ok": True, "text": "a result without signals"}

    with pytest.raises(BrowserDenied) as exc:
        await adapter(spawn).visit("https://a.example/", deadline_s=30, cancel=asyncio.Event())
    assert exc.value.code == "BROWSER_FAILED"
