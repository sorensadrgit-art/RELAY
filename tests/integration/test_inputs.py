"""Intent interpretation effects on the task (worker side) and the clarification
resume route POST /v1/tasks/{id}/inputs (API side)."""

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from relay_api.main import create_app
from relay_api.settings import Settings
from relay_worker.intent import apply_plan, context_and_answers
from relay_worker.providers.model import Intent, MockModelProvider
from relay_worker.queue import Job, complete, lease_job
from tests.conftest import AUDIENCE, ISSUER, DevKeys, MintToken

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "model"


async def _plan(conn: AsyncConnection, tid: uuid.UUID) -> Intent | None:
    """What the worker does with a new task: ask the model, then store its plan."""
    objective = await conn.scalar(text("SELECT objective FROM tasks WHERE id = :t"), {"t": tid})
    context, answers = await context_and_answers(conn, tid)
    proposed = await MockModelProvider(FIXTURES).propose_intent(str(objective), context, answers)
    return await apply_plan(conn, tid, proposed)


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
    admin_engine: AsyncEngine, owner: uuid.UUID, objective: str, state: str
) -> uuid.UUID:
    """A task that was created (events 1,2) and is now in `state`, with one job."""
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner}
        )
        tid = await conn.scalar(
            text(
                "INSERT INTO tasks (owner_id, state, objective, budget, revision) "
                "VALUES (:o, :s, :obj, '{}'::jsonb, 2) RETURNING id"
            ),
            {"o": owner, "s": state, "obj": objective},
        )
        assert isinstance(tid, uuid.UUID)
        for seq, ty in ((1, "task.received"), (2, "task.queued")):
            await conn.execute(
                text(
                    "INSERT INTO task_events (task_id, seq, type, payload) "
                    "VALUES (:t, :s, :ty, CAST(:p AS jsonb))"
                ),
                {"t": tid, "s": seq, "ty": ty, "p": json.dumps({"objective": objective})},
            )
        await conn.execute(
            text("INSERT INTO jobs (task_id, state, attempt) VALUES (:t, 'done', 1)"), {"t": tid}
        )
    return tid


async def _running_job(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, tid: uuid.UUID
) -> Job:
    async with admin_engine.begin() as conn:
        await conn.execute(text("UPDATE jobs SET state = 'queued' WHERE task_id = :t"), {"t": tid})
    async with worker_engine.begin() as conn:
        job = await lease_job(conn, "w-test")
    assert job is not None and job.task_id == tid
    return job


async def _snapshot(admin_engine: AsyncEngine, tid: uuid.UUID) -> tuple[str, list[str], str, int]:
    async with admin_engine.connect() as conn:
        state = await conn.scalar(text("SELECT state FROM tasks WHERE id = :t"), {"t": tid})
        events = (
            (
                await conn.execute(
                    text("SELECT type FROM task_events WHERE task_id = :t ORDER BY seq"), {"t": tid}
                )
            )
            .scalars()
            .all()
        )
        job = (
            await conn.execute(
                text("SELECT state, attempt FROM jobs WHERE task_id = :t"), {"t": tid}
            )
        ).one()
        actions = await conn.scalar(
            text("SELECT count(*) FROM tool_actions WHERE task_id = :t"), {"t": tid}
        )
    assert actions == 0
    return str(state), list(events), str(job.state), int(job.attempt)


async def test_malformed_output_blocks_task_with_code_MODEL_OUTPUT_INVALID(  # noqa: N802
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, uuid.uuid4(), "[malformed] find anything", "RUNNING")
    job = await _running_job(admin_engine, worker_engine, tid)
    async with worker_engine.begin() as conn:
        intent = await _plan(conn, tid)
        assert intent is None
        await complete(conn, job.id, "w-test")
    state, events, job_state, _ = await _snapshot(admin_engine, tid)
    assert state == "BLOCKED"
    assert events[-1] == "task.blocked"
    assert job_state == "done"  # not retried
    async with admin_engine.connect() as conn:
        payload = await conn.scalar(
            text("SELECT payload FROM task_events WHERE task_id = :t AND type = 'task.blocked'"),
            {"t": tid},
        )
    assert payload["code"] == "MODEL_OUTPUT_INVALID"
    assert "Sure!" not in json.dumps(payload)  # raw model output is never exposed


async def test_clarification_sets_needs_input_and_pauses_dispatch(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, uuid.uuid4(), "Find a pool near me", "RUNNING")
    job = await _running_job(admin_engine, worker_engine, tid)
    async with worker_engine.begin() as conn:
        assert await _plan(conn, tid) is None
        await complete(conn, job.id, "w-test")
    state, events, job_state, _ = await _snapshot(admin_engine, tid)
    assert (state, events[-1], job_state) == ("NEEDS_INPUT", "task.needs_input", "done")


async def test_interpret_stores_intent_and_returns_it(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, uuid.uuid4(), "Find the swim program registration", "RUNNING")
    await _running_job(admin_engine, worker_engine, tid)
    async with worker_engine.begin() as conn:
        intent = await _plan(conn, tid)
    assert intent is not None and intent.success_predicate[0] == "program_name"
    async with admin_engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT state, intent, success_predicate FROM tasks WHERE id = :t"), {"t": tid}
            )
        ).one()
    assert row.state == "RUNNING"
    assert row.success_predicate == intent.success_predicate
    assert row.intent["task_type"] == "FIND"


async def test_input_resumes_to_queued(
    client: httpx.AsyncClient,
    mint_token: MintToken,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me, "Find a pool near me", "NEEDS_INPUT")
    r = await client.post(
        f"/v1/tasks/{tid}/inputs",
        json={"answer": "Philadelphia"},
        headers={"Authorization": f"Bearer {mint_token(me)}"},
    )
    assert r.status_code == 202, r.text
    assert r.json()["state"] == "QUEUED"
    state, events, job_state, attempt = await _snapshot(admin_engine, tid)
    assert state == "QUEUED"
    assert events[-2:] == ["task.input_received", "task.queued"]
    assert (job_state, attempt) == ("queued", 0)
    # The worker now sees the answer and the clarification is resolved.
    async with admin_engine.begin() as conn:
        await conn.execute(text("UPDATE tasks SET state = 'RUNNING' WHERE id = :t"), {"t": tid})
    async with worker_engine.begin() as conn:
        await lease_job(conn, "w-test")
        intent = await _plan(conn, tid)
    assert intent is not None and intent.clarification is None
    assert intent.constraints["answer_1"] == "Philadelphia"


async def test_input_on_running_task_409(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me, "Find x", "RUNNING")
    r = await client.post(
        f"/v1/tasks/{tid}/inputs",
        json={"answer": "x"},
        headers={"Authorization": f"Bearer {mint_token(me)}"},
    )
    assert r.status_code == 409
    assert r.json()["code"] == "NOT_AWAITING_INPUT"


async def test_input_other_owner_404(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, uuid.uuid4(), "Find x", "NEEDS_INPUT")
    r = await client.post(
        f"/v1/tasks/{tid}/inputs",
        json={"answer": "x"},
        headers={"Authorization": f"Bearer {mint_token()}"},
    )
    assert r.status_code == 404
