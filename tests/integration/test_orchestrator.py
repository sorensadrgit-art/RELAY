"""FIND vertical slice: lease -> RUNNING -> intent -> fetch (mock transport, stub
DNS) -> evidence -> VERIFYING -> receipt -> terminal, with idempotent replay."""

import asyncio
import dataclasses
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.settings import Settings
from relay_worker import orchestrator
from relay_worker.main import run_once
from relay_worker.orchestrator import Deps
from relay_worker.policy import PolicyController, UrlPolicy
from relay_worker.providers.model import Intent, MockModelProvider
from relay_worker.providers.search import FixtureSearchProvider

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
HTML = (FIXTURES / "web" / "summer_soccer" / "index.html").read_bytes()
OTHER = (
    b"<html><body><main><h1>Other camp</h1>"
    b"<p>Registration opens March 8, 2026.</p></main></body></html>"
)
PUBLIC = "93.184.216.34"
DNS = {"fixture.example": [PUBLIC], "other.example": ["2.2.2.2"]}
OBJECTIVE = "Find the summer soccer program for my 8 year old in Philadelphia"
NOW = datetime.now(UTC)


async def resolver(host: str) -> list[str]:
    return DNS[host]


def handler(request: httpx.Request) -> httpx.Response:
    html = {"content-type": "text/html; charset=utf-8"}
    if request.headers["host"] == "other.example":
        return httpx.Response(200, headers=html, content=OTHER)
    return httpx.Response(200, headers=html, content=HTML)


class ListSearch:
    def __init__(self, urls: list[str]) -> None:
        self.urls = urls

    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        return self.urls


def deps(urls: list[str] | None = None, clock: Callable[[], datetime] | None = None) -> Deps:
    settings = Settings(environment="test")
    return Deps(
        settings=settings,
        model=MockModelProvider(FIXTURES / "model"),
        search=ListSearch(urls)
        if urls is not None
        else FixtureSearchProvider(FIXTURES / "search" / "find.json"),
        policy=PolicyController(settings),
        url_policy=UrlPolicy(resolver=resolver),
        clock=clock or (lambda: datetime.now(UTC)),
        transport=httpx.MockTransport(handler),
    )


async def _seed(admin_engine: AsyncEngine, context_url: str | None = None) -> uuid.UUID:
    owner = uuid.uuid4()
    payload: dict[str, Any] = {
        "objective": OBJECTIVE,
        "context_url": context_url,
        "context_artifact_ids": [],
    }
    async with admin_engine.begin() as conn:
        await conn.execute(text("INSERT INTO profiles (owner_id) VALUES (:o)"), {"o": owner})
        tid = await conn.scalar(
            text(
                "INSERT INTO tasks (owner_id, state, objective, budget, revision) "
                "VALUES (:o, 'QUEUED', :obj, '{}'::jsonb, 1) RETURNING id"
            ),
            {"o": owner, "obj": OBJECTIVE},
        )
        assert isinstance(tid, uuid.UUID)
        for seq, ty, p in ((1, "task.received", payload), (2, "task.queued", {})):
            await conn.execute(
                text(
                    "INSERT INTO task_events (task_id, seq, type, payload) "
                    "VALUES (:t, :s, :ty, CAST(:p AS jsonb))"
                ),
                {"t": tid, "s": seq, "ty": ty, "p": json.dumps(p)},
            )
        await conn.execute(
            text("INSERT INTO jobs (task_id, state) VALUES (:t, 'queued')"), {"t": tid}
        )
    return tid


async def _events(admin_engine: AsyncEngine, tid: uuid.UUID) -> list[Any]:
    async with admin_engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT type, at, payload FROM task_events WHERE task_id = :t ORDER BY seq"),
            {"t": tid},
        )
        return [r for r in rows.all() if r.type != "task.heartbeat"]


async def _one(admin_engine: AsyncEngine, sql: str, tid: uuid.UUID) -> Any:
    async with admin_engine.connect() as conn:
        return (await conn.execute(text(sql), {"t": tid})).one()


async def _all(admin_engine: AsyncEngine, sql: str, tid: uuid.UUID) -> list[Any]:
    async with admin_engine.connect() as conn:
        return list((await conn.execute(text(sql), {"t": tid})).all())


async def test_find_fixture_end_to_end_partial_receipt(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, "https://fixture.example/")
    assert await run_once(worker_engine, deps(), "w1")

    task = await _one(admin_engine, "SELECT state, intent FROM tasks WHERE id = :t", tid)
    assert task.state == "PARTIAL"
    assert task.intent["task_type"] == "FIND"
    receipt = await _one(admin_engine, "SELECT * FROM receipts WHERE task_id = :t", tid)
    assert receipt.status == "PARTIAL"
    assert {c["field"] for c in receipt.confirmed} == {
        "program_name",
        "age_range",
        "registration_period",
        "location",
    }
    assert receipt.uncertain == []
    assert receipt.missing == [{"field": "fee", "value": "Not published"}]
    assert receipt.next_action == {"label": "Open source page", "url": "https://fixture.example/"}
    actions = await _all(
        admin_engine,
        "SELECT seq, state, tool FROM tool_actions WHERE task_id = :t ORDER BY seq",
        tid,
    )
    assert [(a.seq, a.state, a.tool) for a in actions] == [(1, "COMPLETED", "safe_public_fetch")]
    evidence = await _all(
        admin_engine,
        "SELECT url, excerpt, source_quality, doc_sha256 FROM evidence WHERE task_id = :t",
        tid,
    )
    assert len(evidence) == 4
    assert all(
        e.url == "https://fixture.example/" and e.source_quality == "THIRD_PARTY" for e in evidence
    )
    assert all(len(e.excerpt) <= 500 and len(e.doc_sha256) == 64 for e in evidence)
    events = await _events(admin_engine, tid)
    assert [e.type for e in events] == [
        "task.received",
        "task.queued",
        "task.running",
        "task.step",
        "task.verifying",
        "task.partial",
    ]
    assert events[3].payload["text"] == "Read source page: fixture.example"
    assert events[5].payload["status"] == "PARTIAL"
    assert events[5].payload["receipt"]["missing"] == [{"field": "fee", "value": "Not published"}]
    assert events[5].payload["receipt"]["confirmed"][0]["url"] == "https://fixture.example/"
    assert "six-week" not in json.dumps(
        [e.payload for e in events]
    )  # page text never enters events
    job = await _one(admin_engine, "SELECT state FROM jobs WHERE task_id = :t", tid)
    assert job.state == "done"


async def test_first_event_after_running_within_2s(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, "https://fixture.example/")
    await run_once(worker_engine, deps(), "w1")
    events = await _events(admin_engine, tid)
    running = next(e for e in events if e.type == "task.running")
    after = next(e for e in events if e.at > running.at)
    assert after.at - running.at <= timedelta(seconds=2)


async def test_crash_after_fetch_before_receipt_recovers_once(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    tid = await _seed(admin_engine, "https://fixture.example/")
    real = orchestrator.write_receipt
    calls = {"n": 0}

    async def flaky(*args: Any, **kwargs: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("injected crash after fetch")
        await real(*args, **kwargs)

    monkeypatch.setattr(orchestrator, "write_receipt", flaky)
    assert await run_once(worker_engine, deps(), "w1")
    job = await _one(
        admin_engine, "SELECT state, attempt, last_error FROM jobs WHERE task_id = :t", tid
    )
    assert (job.state, job.attempt) == ("queued", 1)
    assert "injected" in job.last_error
    task = await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    assert task.state == "RUNNING"
    assert (await _all(admin_engine, "SELECT 1 FROM receipts WHERE task_id = :t", tid)) == []

    async with admin_engine.begin() as conn:  # the retry delay has passed
        await conn.execute(text("UPDATE jobs SET run_after = now() WHERE task_id = :t"), {"t": tid})
    assert await run_once(worker_engine, deps(), "w2")

    assert calls["n"] == 2
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state == "PARTIAL"
    assert len(await _all(admin_engine, "SELECT 1 FROM receipts WHERE task_id = :t", tid)) == 1
    assert len(await _all(admin_engine, "SELECT 1 FROM evidence WHERE task_id = :t", tid)) == 4
    actions = await _all(
        admin_engine, "SELECT seq, state FROM tool_actions WHERE task_id = :t ORDER BY seq", tid
    )
    assert [(a.seq, a.state) for a in actions] == [
        (1, "COMPLETED")
    ]  # replay skipped the completed read
    types = [e.type for e in await _events(admin_engine, tid)]
    assert types.count("task.running") == 1 and types.count("task.step") == 1
    assert types[-2:] == ["task.verifying", "task.partial"]
    seqs = [
        r.seq
        for r in await _all(
            admin_engine, "SELECT seq FROM task_events WHERE task_id = :t ORDER BY seq", tid
        )
    ]
    assert seqs == list(range(1, len(seqs) + 1))


async def test_policy_denied_candidate_recorded_as_denied_and_task_continues(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine)
    await run_once(
        worker_engine, deps(urls=["http://10.0.0.5/admin", "https://fixture.example/"]), "w1"
    )
    actions = await _all(
        admin_engine,
        "SELECT seq, state, result FROM tool_actions WHERE task_id = :t ORDER BY seq",
        tid,
    )
    assert [(a.seq, a.state) for a in actions] == [(1, "DENIED"), (2, "COMPLETED")]
    assert actions[0].result["code"] == "POLICY_PRIVATE_ADDRESS"
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state == "PARTIAL"
    assert (
        await _all(
            admin_engine,
            "SELECT 1 FROM evidence WHERE task_id = :t AND url LIKE 'http://10.%'",
            tid,
        )
    ) == []


async def test_all_candidates_denied_yields_blocked_with_alternative_text(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine)
    await run_once(worker_engine, deps(urls=["http://10.0.0.5/", "http://127.0.0.1/"]), "w1")
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state == "BLOCKED"
    receipt = await _one(
        admin_engine, "SELECT status, next_action, missing FROM receipts WHERE task_id = :t", tid
    )
    assert receipt.status == "BLOCKED" and receipt.next_action is None and len(receipt.missing) == 5
    last = (await _events(admin_engine, tid))[-1]
    assert last.type == "task.blocked"
    assert last.payload["code"] == "POLICY_PRIVATE_ADDRESS"
    assert "public" in last.payload["message"].lower()  # tells the person what to try instead


async def test_deadline_before_any_page_is_read_yields_blocked_not_partial(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    # Nothing was read, so "Not published" would be a claim about pages never seen.
    tid = await _seed(admin_engine, "https://fixture.example/")
    await run_once(worker_engine, deps(clock=lambda: datetime.now(UTC) + timedelta(hours=1)), "w1")
    actions = await _all(
        admin_engine, "SELECT state, result FROM tool_actions WHERE task_id = :t", tid
    )
    assert [(a.state, a.result["code"]) for a in actions] == [("DENIED", "POLICY_DEADLINE")]
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state == "BLOCKED"
    last = (await _events(admin_engine, tid))[-1]
    assert last.type == "task.blocked"
    assert (last.payload["status"], last.payload["code"]) == ("BLOCKED", "POLICY_DEADLINE")
    assert "time" in last.payload["message"].lower()
    assert last.payload["receipt"]["status"] == "BLOCKED"  # the stream carries the receipt


async def test_deadline_restarts_when_a_task_resumes_after_clarification(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    # A task that asked a question and was re-queued carries an old task.running event.
    # The 90 s budget belongs to this run, not to the one that stopped to ask.
    tid = await _seed(admin_engine, "https://fixture.example/")
    async with admin_engine.begin() as conn:
        for seq, ty, hours_ago in ((3, "task.running", 2), (4, "task.queued", 0)):
            await conn.execute(
                text(
                    "INSERT INTO task_events (task_id, seq, type, payload, at) VALUES "
                    "(:t, :s, :ty, '{}'::jsonb, now() - make_interval(hours => :h))"
                ),
                {"t": tid, "s": seq, "ty": ty, "h": hours_ago},
            )
    assert await run_once(worker_engine, deps(), "w1")
    actions = await _all(admin_engine, "SELECT state FROM tool_actions WHERE task_id = :t", tid)
    assert [a.state for a in actions] == ["COMPLETED"]
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    ).state == "PARTIAL"


async def test_unreachable_page_is_skipped_not_fatal(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    tid = await _seed(admin_engine, "https://fixture.example/")
    d = deps()
    d.transport = httpx.MockTransport(refuse)
    assert await run_once(worker_engine, d, "w1")
    actions = await _all(
        admin_engine, "SELECT state, result FROM tool_actions WHERE task_id = :t", tid
    )
    assert [(a.state, a.result["code"]) for a in actions] == [("FAILED", "FETCH_TRANSPORT")]
    row = await _one(
        admin_engine,
        "SELECT t.state, j.state AS job_state FROM tasks t JOIN jobs j ON j.task_id = t.id "
        "WHERE t.id = :t",
        tid,
    )
    assert (row.state, row.job_state) == ("BLOCKED", "done")  # one attempt, no retries


async def test_no_job_returns_false(worker_engine: AsyncEngine) -> None:
    await asyncio.sleep(0)
    assert await run_once(worker_engine, deps(), "idle") is False


async def test_empty_search_candidates_yields_blocked_not_partial(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    # No context URL and search returns no matches: the receipt must be BLOCKED,
    # not PARTIAL with every field "Not published" about pages never seen.
    tid = await _seed(admin_engine)
    d = deps(urls=[])
    assert await run_once(worker_engine, d, "w-empty")
    task = await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    assert task.state == "BLOCKED"
    receipt = await _one(admin_engine, "SELECT status FROM receipts WHERE task_id = :t", tid)
    assert receipt.status == "BLOCKED"
    last = (await _events(admin_engine, tid))[-1]
    assert last.type == "task.blocked"
    assert last.payload["code"] == "NO_CANDIDATES"


async def test_a_huge_page_is_cut_for_the_model_and_the_cut_is_recorded(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    filler = b"<p>" + b"Nothing about the camp in this paragraph. " * 5000 + b"</p>"
    page = HTML.replace(b"</main>", filler + b"</main>")
    assert len(page) > len(HTML) + 200_000
    seen: list[str] = []

    class Spy(MockModelProvider):
        async def extract_claims(self, objective: str, intent: Intent, text: str) -> Any:
            seen.append(text)
            return await super().extract_claims(objective, intent, text)

    d = dataclasses.replace(
        deps(["https://fixture.example/"]),
        model=Spy(FIXTURES / "model"),
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, headers={"content-type": "text/html"}, content=page)
        ),
    )
    tid = await _seed(admin_engine)
    assert await run_once(worker_engine, d, "w1")

    assert len(seen) == 1 and len(seen[0]) <= d.settings.model_max_page_chars
    action = await _one(admin_engine, "SELECT result FROM tool_actions WHERE task_id = :t", tid)
    assert action.result["chars_cut"] > 100_000
    assert any(v["supported"] for v in action.result["verified"])


async def test_the_task_row_is_always_locked_before_the_job_row(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The background heartbeat locks task then job. A step that takes them the other way
    round deadlocks with it, and the killed job counts as a failed run."""
    tid = await _seed(admin_engine, "https://fixture.example/")
    real, unlocked, calls = orchestrator.heartbeat, [], 0

    async def spy(*args: Any, **kw: Any) -> datetime:
        nonlocal calls
        calls += 1
        async with admin_engine.connect() as other:
            free = await other.scalar(
                text("SELECT id FROM tasks WHERE id = :t FOR UPDATE SKIP LOCKED"), {"t": tid}
            )
            if free is not None:
                unlocked.append(calls)
        return await real(*args, **kw)

    monkeypatch.setattr(orchestrator, "heartbeat", spy)
    assert await run_once(worker_engine, deps(), "w1")
    assert calls >= 3 and unlocked == []
