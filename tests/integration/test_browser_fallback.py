"""Browser fallback (Plan 4): a fetched page with too little text tries the gated
browser as its own tool action; stop signals block the task; the flag OFF path
never proposes a browser action."""

import asyncio
import dataclasses
import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.settings import Settings
from relay_worker.adapters.extract import extract_text
from relay_worker.adapters.fetch import FetchResult
from relay_worker.browser import BrowserResult, BrowserStop
from relay_worker.main import run_once
from relay_worker.orchestrator import Deps
from relay_worker.policy import PolicyController

from .test_orchestrator import HTML, _all, _events, _one, _seed, deps

THIN = b"<html><body><main><p>Loading\xe2\x80\xa6</p></main></body></html>"
URL = "https://fixture.example/"


def thin_transport(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html"}, content=THIN)


def rendered() -> BrowserResult:
    page = extract_text(
        FetchResult(
            url_final=URL,
            status=200,
            content_type="text/html",
            body=HTML,
            sha256="x",
            retrieved_at=datetime.now(UTC),
            hops=[URL],
        )
    )
    return BrowserResult(
        url_final=URL,
        status=200,
        title="Summer Soccer",
        text=page.text,
        links=page.links,
        retrieved_at=datetime.now(UTC),
        sha256=hashlib.sha256(page.text.encode()).hexdigest(),
    )


class FakeBrowser:
    def __init__(self, outcome: BrowserResult | Exception) -> None:
        self.outcome = outcome
        self.calls: list[str] = []

    async def visit(self, url: str, *, deadline_s: float, cancel: asyncio.Event) -> BrowserResult:
        self.calls.append(url)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def browser_deps(browser: Any, enabled: bool = True) -> Deps:
    settings = Settings(environment="test", browser_enabled=enabled)
    return dataclasses.replace(
        deps([URL]),
        settings=settings,
        policy=PolicyController(settings),
        transport=httpx.MockTransport(thin_transport),
        browser=browser,
    )


async def _actions(admin_engine: AsyncEngine, tid: uuid.UUID) -> list[tuple[int, str, str]]:
    rows = await _all(
        admin_engine,
        "SELECT seq, tool, state FROM tool_actions WHERE task_id = :t ORDER BY seq",
        tid,
    )
    return [(r.seq, r.tool, r.state) for r in rows]


async def test_thin_fetch_falls_back_to_the_browser_text(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    browser = FakeBrowser(rendered())
    tid = await _seed(admin_engine, URL)
    assert await run_once(worker_engine, browser_deps(browser), "w1")
    assert browser.calls == [URL]
    assert await _actions(admin_engine, tid) == [
        (1, "safe_public_fetch", "COMPLETED"),
        (1001, "browser_action", "COMPLETED"),
    ]
    receipt = await _one(admin_engine, "SELECT * FROM receipts WHERE task_id = :t", tid)
    assert receipt.status == "PARTIAL"
    assert "program_name" in {c["field"] for c in receipt.confirmed}
    evidence = await _all(
        admin_engine, "SELECT tool_action_id FROM evidence WHERE task_id = :t", tid
    )
    browser_action = await _one(
        admin_engine, "SELECT id FROM tool_actions WHERE task_id = :t AND seq = 1001", tid
    )
    assert {e.tool_action_id for e in evidence} == {browser_action.id}


async def test_login_wall_blocks_the_task_with_its_code(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, URL)
    assert await run_once(
        worker_engine, browser_deps(FakeBrowser(BrowserStop("BROWSER_LOGIN"))), "w1"
    )
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state == "BLOCKED"
    assert await _actions(admin_engine, tid) == [
        (1, "safe_public_fetch", "COMPLETED"),
        (1001, "browser_action", "FAILED"),
    ]
    last = (await _events(admin_engine, tid))[-1]
    assert last.type == "task.blocked" and last.payload["code"] == "BROWSER_LOGIN"
    assert "sign-in" in last.payload["message"]


async def test_flag_off_never_proposes_a_browser_action(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    browser = FakeBrowser(rendered())
    tid = await _seed(admin_engine, URL)
    assert await run_once(worker_engine, browser_deps(browser, enabled=False), "w1")
    assert browser.calls == []
    actions = await _actions(admin_engine, tid)
    assert (1001, "browser_action", "DENIED") in actions
    denied = await _one(
        admin_engine, "SELECT result FROM tool_actions WHERE task_id = :t AND seq = 1001", tid
    )
    assert denied.result == {"code": "POLICY_TOOL_DISABLED"}


async def test_no_adapter_means_fetch_only(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, URL)
    assert await run_once(worker_engine, browser_deps(None, enabled=True), "w1")
    assert [a[1] for a in await _actions(admin_engine, tid)] == ["safe_public_fetch"]
