"""Cancellation: the API acknowledges at once; an idle task is finalised in the
same request; a running worker notices within one poll, aborts the in-flight
fetch within the grace period, and never starts another tool action."""

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.main import create_app
from relay_api.settings import Settings
from relay_worker import main as worker_main
from relay_worker import orchestrator
from relay_worker.main import run_once
from relay_worker.orchestrator import Deps
from relay_worker.policy import PolicyController, UrlPolicy
from relay_worker.providers.model import Intent, MockModelProvider
from tests.conftest import AUDIENCE, ISSUER, DevKeys, MintToken

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
HTML = (FIXTURES / "web" / "summer_soccer" / "index.html").read_bytes()
PUBLIC = "93.184.216.34"
OBJECTIVE = "Find the summer soccer program for my 8 year old in Philadelphia"


async def resolver(host: str) -> list[str]:
    return [PUBLIC]


class Slow:
    """Serves /slow as a stream that sends one chunk, then waits until released."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    def handler(self, request: httpx.Request) -> httpx.Response:
        html = {"content-type": "text/html; charset=utf-8"}
        if request.url.path == "/slow":
            return httpx.Response(200, headers=html, stream=_SlowStream(self))
        return httpx.Response(200, headers=html, content=HTML)


class _SlowStream(httpx.AsyncByteStream):
    def __init__(self, slow: Slow) -> None:
        self._slow = slow

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"<html><body><main><h1>Slow page</h1>"
        self._slow.started.set()
        await self._slow.release.wait()
        yield b"</main></body></html>"


class ListSearch:
    def __init__(self, urls: list[str]) -> None:
        self.urls = urls

    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        return self.urls


def deps(slow: Slow, urls: list[str]) -> Deps:
    settings = Settings(environment="test")
    return Deps(
        settings=settings,
        model=MockModelProvider(FIXTURES / "model"),
        search=ListSearch(urls),
        policy=PolicyController(settings),
        url_policy=UrlPolicy(resolver=resolver),
        transport=httpx.MockTransport(slow.handler),
    )


@pytest_asyncio.fixture
async def client(
    api_url: str, admin_engine: AsyncEngine, dev_keys: DevKeys
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(
        Settings(
            environment="test",
            jwt_issuer=ISSUER,
            jwt_audience=AUDIENCE,
            jwt_dev_public_key_pem=dev_keys.public_pem,
            api_database_url=api_url,
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    await app.state.engine.dispose()


async def _seed(
    admin_engine: AsyncEngine, owner: uuid.UUID, state: str = "QUEUED", job_state: str = "queued"
) -> uuid.UUID:
    payload: dict[str, Any] = {
        "objective": OBJECTIVE,
        "context_url": None,
        "context_artifact_ids": [],
    }
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner}
        )
        tid = await conn.scalar(
            text(
                "INSERT INTO tasks (owner_id, state, objective, budget, revision) "
                "VALUES (:o, :s, :obj, '{}'::jsonb, 1) RETURNING id"
            ),
            {"o": owner, "s": state, "obj": OBJECTIVE},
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
            text("INSERT INTO jobs (task_id, state) VALUES (:t, :js)"), {"t": tid, "js": job_state}
        )
    return tid


async def _events(admin_engine: AsyncEngine, tid: uuid.UUID) -> list[Any]:
    async with admin_engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT type, at, payload FROM task_events WHERE task_id = :t ORDER BY seq"),
            {"t": tid},
        )
        return [r for r in rows.all() if r.type != "task.heartbeat"]


async def _rows(admin_engine: AsyncEngine, sql: str, tid: uuid.UUID) -> list[Any]:
    async with admin_engine.connect() as conn:
        return list((await conn.execute(text(sql), {"t": tid})).all())


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_cancel_ack_event_written_within_2s(
    client: httpx.AsyncClient, admin_engine: AsyncEngine, mint_token: MintToken
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me)
    t0 = time.monotonic()
    r = await client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me)))
    elapsed = time.monotonic() - t0
    assert r.status_code == 202, r.text
    body = r.json()
    assert elapsed < 2.0
    acknowledged = datetime.fromisoformat(body["acknowledged_at"])
    assert datetime.now(UTC) - acknowledged < timedelta(seconds=2)
    # nothing was running, so the request finalised the task itself
    assert body["state"] == "CANCELLED"
    types = [e.type for e in await _events(admin_engine, tid)]
    assert types[-2:] == ["task.cancel_requested", "task.cancelled"]
    job = (await _rows(admin_engine, "SELECT state FROM jobs WHERE task_id = :t", tid))[0]
    assert job.state == "done"


async def test_cancel_is_idempotent_while_requested(
    client: httpx.AsyncClient, admin_engine: AsyncEngine, mint_token: MintToken
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me, state="RUNNING", job_state="leased")
    first = await client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me)))
    second = await client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me)))
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert first.json()["state"] == "CANCEL_REQUESTED"  # a leased job: the worker finalises
    types = [e.type for e in await _events(admin_engine, tid)]
    assert types.count("task.cancel_requested") == 1


async def _cancel_in_flight(
    client: httpx.AsyncClient,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    mint_token: MintToken,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[uuid.UUID, float, datetime]:
    """Start a run whose first fetch stalls, cancel it mid-stream, wait for the run
    to end. Returns (task id, seconds from cancel request to run end, ack time)."""
    monkeypatch.setattr(orchestrator, "CANCEL_GRACE_S", 1.0)
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me)
    slow = Slow()
    run = asyncio.create_task(
        run_once(
            worker_engine,
            deps(slow, ["https://fixture.example/slow", "https://fixture.example/"]),
            "w-cancel",
        )
    )
    await asyncio.wait_for(slow.started.wait(), 15)
    t0 = time.monotonic()
    r = await client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me)))
    assert r.status_code == 202, r.text
    assert r.json()["state"] == "CANCEL_REQUESTED"
    assert await asyncio.wait_for(run, 15)
    return tid, time.monotonic() - t0, datetime.fromisoformat(r.json()["acknowledged_at"])


async def test_no_tool_action_created_after_cancel_seq(
    client: httpx.AsyncClient,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    mint_token: MintToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tid, _, acknowledged = await _cancel_in_flight(
        client, admin_engine, worker_engine, mint_token, monkeypatch
    )
    actions = await _rows(
        admin_engine,
        "SELECT seq, state, created_at FROM tool_actions WHERE task_id = :t ORDER BY seq",
        tid,
    )
    assert [(a.seq, a.state) for a in actions] == [
        (1, "CANCELLED")
    ]  # the second candidate never started
    assert max(a.created_at for a in actions) < acknowledged
    types = [e.type for e in await _events(admin_engine, tid)]
    assert types[-2:] == ["task.cancel_requested", "task.cancelled"]
    assert "task.verifying" not in types


async def test_in_flight_fetch_aborted_within_5s(
    client: httpx.AsyncClient,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    mint_token: MintToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, seconds, _ = await _cancel_in_flight(
        client, admin_engine, worker_engine, mint_token, monkeypatch
    )
    assert seconds < 5.0


async def test_cancelled_receipt_absent_and_state_cancelled(
    client: httpx.AsyncClient,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    mint_token: MintToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tid, _, _ = await _cancel_in_flight(
        client, admin_engine, worker_engine, mint_token, monkeypatch
    )
    assert (await _rows(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid))[
        0
    ].state == "CANCELLED"
    assert await _rows(admin_engine, "SELECT 1 FROM receipts WHERE task_id = :t", tid) == []
    assert await _rows(admin_engine, "SELECT 1 FROM evidence WHERE task_id = :t", tid) == []
    last = (await _events(admin_engine, tid))[-1]
    assert last.type == "task.cancelled" and last.payload == {"status": "CANCELLED"}
    assert (await _rows(admin_engine, "SELECT state FROM jobs WHERE task_id = :t", tid))[
        0
    ].state == "done"


async def test_cancel_terminal_409(
    client: httpx.AsyncClient, admin_engine: AsyncEngine, mint_token: MintToken
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me, state="PARTIAL", job_state="done")
    r = await client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me)))
    assert r.status_code == 409
    assert r.json()["code"] == "NOT_CANCELLABLE"
    assert "task.cancel_requested" not in [e.type for e in await _events(admin_engine, tid)]


async def test_cancel_other_owner_404(
    client: httpx.AsyncClient, admin_engine: AsyncEngine, mint_token: MintToken
) -> None:
    tid = await _seed(admin_engine, uuid.uuid4())
    r = await client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(uuid.uuid4())))
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"
    assert (await _rows(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid))[
        0
    ].state == "QUEUED"


async def _pause_dispatch(
    monkeypatch: pytest.MonkeyPatch, at: str = "_propose"
) -> tuple[asyncio.Event, asyncio.Event]:
    """Hold the worker inside a dispatch: at _propose it sits between the revocation
    check and the IN_FLIGHT commit; at _url_denial it sits just before the
    dispatch transaction opens."""
    paused, resume = asyncio.Event(), asyncio.Event()
    original = getattr(orchestrator, at)

    async def pausing(*args: Any, **kwargs: Any) -> Any:
        paused.set()
        await resume.wait()
        return await original(*args, **kwargs)

    monkeypatch.setattr(orchestrator, at, pausing)
    return paused, resume


async def test_cancel_during_dispatch_waits_for_the_dispatch_to_commit(
    client: httpx.AsyncClient,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    mint_token: MintToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Review Focus 4: a cancel landing between the revocation check and the dispatch
    # commit must not leave a tool action created after the cancel_requested seq.
    monkeypatch.setattr(orchestrator, "CANCEL_GRACE_S", 1.0)
    paused, resume = await _pause_dispatch(monkeypatch)
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me)
    slow = Slow()
    run = asyncio.create_task(
        run_once(worker_engine, deps(slow, ["https://fixture.example/slow"]), "w-race")
    )
    await asyncio.wait_for(paused.wait(), 15)
    cancel = asyncio.create_task(
        client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me)))
    )
    await asyncio.sleep(0.5)
    assert not cancel.done()  # the dispatch holds the task row; the cancel queues behind it
    resume.set()
    r = await asyncio.wait_for(cancel, 15)
    assert r.status_code == 202, r.text
    assert await asyncio.wait_for(run, 15)
    actions = await _rows(admin_engine, "SELECT state FROM tool_actions WHERE task_id = :t", tid)
    assert [a.state for a in actions] == ["CANCELLED"]  # dispatched first, then stopped
    assert (await _task(admin_engine, tid)).state == "CANCELLED"


async def test_lost_lease_during_dispatch_writes_nothing_and_worker_survives(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A reclaim happens while this worker is stalled before its dispatch transaction;
    # once that transaction holds the job row, lease_job's SKIP LOCKED passes it by.
    paused, resume = await _pause_dispatch(monkeypatch, at="_url_denial")
    tid = await _seed(admin_engine, uuid.uuid4())
    slow = Slow()
    run = asyncio.create_task(
        run_once(worker_engine, deps(slow, ["https://fixture.example/"]), "w-stale")
    )
    await asyncio.wait_for(paused.wait(), 15)
    async with admin_engine.begin() as conn:  # another worker reclaimed the expired lease
        await conn.execute(
            text("UPDATE jobs SET leased_by = 'w-fresh' WHERE task_id = :t"), {"t": tid}
        )
    resume.set()
    assert await asyncio.wait_for(run, 15)  # returns instead of killing the worker loop
    assert await _rows(admin_engine, "SELECT id FROM tool_actions WHERE task_id = :t", tid) == []
    assert (await _task(admin_engine, tid)).state == "RUNNING"  # the fresh worker owns it


async def test_fetch_past_the_task_deadline_fails_the_step_and_blocks(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    # A server trickling bytes must not hold a task past its deadline.
    tid = await _seed(admin_engine, uuid.uuid4())
    slow = Slow()
    d = deps(slow, ["https://fixture.example/slow"])
    d.settings = Settings(environment="test", task_deadline_s=1)
    d.policy = PolicyController(d.settings)
    assert await asyncio.wait_for(run_once(worker_engine, d, "w-deadline"), 15)
    actions = await _rows(
        admin_engine, "SELECT state, result FROM tool_actions WHERE task_id = :t", tid
    )
    assert [(a.state, a.result["code"]) for a in actions] == [("FAILED", "FETCH_DEADLINE")]
    task = await _task(admin_engine, tid)
    assert task.state == "BLOCKED"
    last = (await _events(admin_engine, tid))[-1]
    assert (last.type, last.payload["code"]) == ("task.blocked", "POLICY_DEADLINE")


async def _rows(admin_engine: AsyncEngine, sql: str, tid: uuid.UUID) -> list[Any]:
    async with admin_engine.connect() as conn:
        return list((await conn.execute(text(sql), {"t": tid})).all())


async def _task(admin_engine: AsyncEngine, tid: uuid.UUID) -> Any:
    [row] = await _rows(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
    return row


async def test_dns_stall_bounded_by_task_deadline(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    # A slow DNS resolver must not hold the worker past the task deadline.
    async def slow_resolver(host: str) -> list[str]:
        await asyncio.sleep(30)  # never returns
        return [PUBLIC]

    d = deps(Slow(), ["https://fixture.example/"])
    d.url_policy = UrlPolicy(resolver=slow_resolver)
    d.settings = Settings(environment="test", task_deadline_s=2)
    d.policy = PolicyController(d.settings)
    tid = await _seed(admin_engine, uuid.uuid4())
    t0 = asyncio.get_running_loop().time()
    assert await asyncio.wait_for(run_once(worker_engine, d, "w-dns-stall"), 15)
    elapsed = asyncio.get_running_loop().time() - t0
    assert elapsed < 10  # bounded by the 2 s deadline, not the 30 s DNS stall
    task = await _task(admin_engine, tid)
    assert task.state == "BLOCKED"


async def test_stale_worker_after_fetch_writes_nothing(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A worker whose lease expires during a fetch must not persist evidence or
    # mark the action COMPLETED; the fresh worker owns the task.
    from relay_worker.queue import LeaseLost

    original = orchestrator.heartbeat
    call_count = {"n": 0}

    async def fail_second_heartbeat(*args: Any, **kwargs: Any) -> Any:
        call_count["n"] += 1
        if call_count["n"] >= 2:  # the post-fetch fence
            raise LeaseLost("stale")
        return await original(*args, **kwargs)

    monkeypatch.setattr(orchestrator, "heartbeat", fail_second_heartbeat)
    tid = await _seed(admin_engine, uuid.uuid4())
    # The run survives the LeaseLost (run_once catches it), but no evidence is written.
    assert await asyncio.wait_for(
        run_once(
            worker_engine,
            deps(Slow(), ["https://fixture.example/"]),
            "w-stale-fetch",
        ),
        15,
    )
    evidence = await _rows(admin_engine, "SELECT 1 FROM evidence WHERE task_id = :t", tid)
    assert evidence == []
    task = await _task(admin_engine, tid)
    assert task.state == "RUNNING"  # still owned by the fresh worker


class Asks(MockModelProvider):
    """A model that thinks until released, then asks the user a question."""

    def __init__(self) -> None:
        super().__init__(FIXTURES / "model")
        self.thinking = asyncio.Event()
        self.release = asyncio.Event()

    async def propose_intent(
        self, objective: str, context: dict[str, Any], answers: dict[str, str]
    ) -> Intent:
        self.thinking.set()
        await self.release.wait()
        return Intent(task_type="FIND", success_predicate=["fee"], clarification="Which city?")


async def _state(admin_engine: AsyncEngine, tid: uuid.UUID) -> tuple[str, str]:
    sql = "SELECT t.state, j.state AS job FROM tasks t JOIN jobs j ON j.task_id = t.id"
    [row] = await _rows(admin_engine, sql + " WHERE t.id = :t", tid)
    return row.state, row.job


async def test_stop_while_the_model_thinks_is_immediate_and_final(
    client: httpx.AsyncClient,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    mint_token: MintToken,
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me)
    model = Asks()
    d = deps(Slow(), [])
    d.model = model
    run = asyncio.create_task(run_once(worker_engine, d, "w-ask"))
    await asyncio.wait_for(model.thinking.wait(), 10)
    # The call never answers: Stop must neither wait for it nor leave it running.
    r = await asyncio.wait_for(
        client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me))), 3
    )
    assert r.status_code == 202, r.text
    assert await asyncio.wait_for(run, 5)
    assert await _state(admin_engine, tid) == ("CANCELLED", "done")
    types = [e.type for e in await _events(admin_engine, tid)]
    assert types[-1] == "task.cancelled" and "task.needs_input" not in types


async def test_stop_just_before_the_job_is_marked_done_still_ends_the_task(
    client: httpx.AsyncClient,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    mint_token: MintToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The question is stored and the job is still leased: the API leaves the end to the
    worker, which used to mark the job done and nothing else. The account was then locked."""
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me)
    model = Asks()
    model.release.set()
    d = deps(Slow(), [])
    d.model = model
    real = worker_main.run_job

    async def then_stop(*args: Any) -> None:
        await real(*args)
        r = await client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me)))
        assert r.json()["state"] == "CANCEL_REQUESTED"

    monkeypatch.setattr(worker_main, "run_job", then_stop)
    assert await run_once(worker_engine, d, "w-ask")
    assert await _state(admin_engine, tid) == ("CANCELLED", "done")


async def test_stop_again_ends_a_task_nobody_is_running(
    client: httpx.AsyncClient, admin_engine: AsyncEngine, mint_token: MintToken
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me, state="CANCEL_REQUESTED", job_state="done")
    async with admin_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO task_events (task_id, seq, type, payload) "
                "VALUES (:t, 3, 'task.cancel_requested', '{}'::jsonb)"
            ),
            {"t": tid},
        )
    r = await client.post(f"/v1/tasks/{tid}/cancellations", headers=_auth(mint_token(me)))
    assert r.status_code == 202 and r.json()["state"] == "CANCELLED"
    assert (await _state(admin_engine, tid))[0] == "CANCELLED"
