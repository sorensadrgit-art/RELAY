"""Browser fallback (Plan 4): a fetched page with too little text tries the gated
browser as its own tool action; stop signals block the task; the flag OFF path
never proposes a browser action."""

import asyncio
import dataclasses
import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.settings import Settings
from relay_worker.adapters.extract import extract_text
from relay_worker.adapters.fetch import FetchResult
from relay_worker.browser import BrowserDenied, BrowserResult, BrowserStop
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


def browser_deps(browser: Any, enabled: bool = True, **overrides: Any) -> Deps:
    settings = Settings(environment="test", browser_enabled=enabled, **overrides)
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
    usage = await _one(
        admin_engine, "SELECT est_cost_cents FROM usage_ledger WHERE task_id = :t", tid
    )
    assert usage.est_cost_cents == 2  # the browser action's reserve is accrued, not only held


async def test_replay_after_a_stop_keeps_the_stop_code(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """A crash between the browser stop and _finish leaves the fetch row COMPLETED with
    nothing verified; the replay must still block with the stop code, not report a
    partial about a page it never read."""
    tid = await _seed(admin_engine, URL)
    stopped = {
        "url_final": URL,
        "sha256": "x",
        "status": 200,
        "verified": [],
        "stop_code": "BROWSER_LOGIN",
    }
    async with admin_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO tool_actions (task_id, seq, tool, request, state, result) VALUES "
                "(:t, 1, 'safe_public_fetch', CAST(:q AS jsonb), 'COMPLETED', CAST(:r AS jsonb))"
            ),
            {"t": tid, "q": json.dumps({"url": URL}), "r": json.dumps(stopped)},
        )
    browser = FakeBrowser(rendered())
    assert await run_once(worker_engine, browser_deps(browser), "w2")
    assert browser.calls == []  # the replay reuses the row, it does not visit again
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state == "BLOCKED"
    last = (await _events(admin_engine, tid))[-1]
    assert last.type == "task.blocked" and last.payload["code"] == "BROWSER_LOGIN"


async def test_cancel_during_the_browser_visit_cancels_the_fetch_action(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """The adapter raises BROWSER_CANCELLED once the cancel event fires mid-visit: both
    actions end CANCELLED, nothing is extracted from the thin fetch text, and no
    'could not render' step is written for what the user did on purpose."""
    tid = await _seed(admin_engine, URL)

    class Cancelling(FakeBrowser):
        async def visit(
            self, url: str, *, deadline_s: float, cancel: asyncio.Event
        ) -> BrowserResult:
            async with admin_engine.begin() as conn:  # what the API's cancel endpoint does
                await conn.execute(
                    text("UPDATE tasks SET state = 'CANCEL_REQUESTED' WHERE id = :t"), {"t": tid}
                )
            cancel.set()  # what _watch does once it sees that state
            raise BrowserDenied("BROWSER_CANCELLED")

    assert await run_once(worker_engine, browser_deps(Cancelling(rendered())), "w1")
    assert await _actions(admin_engine, tid) == [
        (1, "safe_public_fetch", "CANCELLED"),
        (1001, "browser_action", "CANCELLED"),
    ]
    events = await _events(admin_engine, tid)
    assert events[-1].type == "task.cancelled"
    assert not any(e.payload.get("text") == "Could not render a page" for e in events)
    assert await _all(admin_engine, "SELECT id FROM evidence WHERE task_id = :t", tid) == []


async def test_browser_budget_denial_stops_the_task(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """The browser's 2-cent reserve reaches a 2-cent cap where the fetch's 0 did not: a
    policy stop code, as on the fetch path, not a silent skip that ends in a partial
    about a page nobody could read."""
    browser = FakeBrowser(rendered())
    tid = await _seed(admin_engine, URL)
    assert await run_once(worker_engine, browser_deps(browser, cost_cap_cents=2), "w1")
    assert browser.calls == []
    assert await _actions(admin_engine, tid) == [
        (1, "safe_public_fetch", "COMPLETED"),
        (1001, "browser_action", "DENIED"),
    ]
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state == "BLOCKED"
    last = (await _events(admin_engine, tid))[-1]
    assert last.type == "task.blocked" and last.payload["code"] == "POLICY_BUDGET"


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


async def test_flag_off_denies_the_browser_action_without_spawning(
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
    # M17: disabling the browser keeps the fetch-only flow; it is not a stop like a budget.
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state != "BLOCKED"
    assert (1, "safe_public_fetch", "COMPLETED") in actions


async def test_cancel_that_lands_as_the_visit_succeeds_finalizes_both_actions(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """The adapter accepts a finished child even when the cancel event is already set, so
    _browse can return a rendered page after a cancel. Both rows must still end CANCELLED;
    an IN_FLIGHT row left behind would sit in the execution history and the data export."""
    tid = await _seed(admin_engine, URL)

    class CancelledLate(FakeBrowser):
        async def visit(
            self, url: str, *, deadline_s: float, cancel: asyncio.Event
        ) -> BrowserResult:
            async with admin_engine.begin() as conn:
                await conn.execute(
                    text("UPDATE tasks SET state = 'CANCEL_REQUESTED' WHERE id = :t"), {"t": tid}
                )
            cancel.set()
            return await super().visit(url, deadline_s=deadline_s, cancel=cancel)

    assert await run_once(worker_engine, browser_deps(CancelledLate(rendered())), "w1")
    assert await _actions(admin_engine, tid) == [
        (1, "safe_public_fetch", "CANCELLED"),
        (1001, "browser_action", "CANCELLED"),
    ]
    assert (await _events(admin_engine, tid))[-1].type == "task.cancelled"


async def test_no_adapter_means_fetch_only(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, URL)
    assert await run_once(worker_engine, browser_deps(None, enabled=True), "w1")
    assert [a[1] for a in await _actions(admin_engine, tid)] == ["safe_public_fetch"]
