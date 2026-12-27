"""Lease queue on the jobs table, exercised as the relay_worker role."""

import asyncio
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_worker.main import run_once
from relay_worker.queue import (
    MAX_ATTEMPTS,
    LeaseLost,
    complete,
    fail,
    heartbeat,
    lease_job,
    retire_crashed,
)

from .test_orchestrator import _one, _seed, deps


async def _seed_jobs(admin_engine: AsyncEngine, n: int) -> list[uuid.UUID]:
    owner = uuid.uuid4()
    ids: list[uuid.UUID] = []
    async with admin_engine.begin() as conn:
        await conn.execute(text("INSERT INTO profiles (owner_id) VALUES (:o)"), {"o": owner})
        for i in range(n):
            tid = await conn.scalar(
                text(
                    "INSERT INTO tasks (owner_id, state, objective, budget) "
                    "VALUES (:o, 'QUEUED', :obj, '{}'::jsonb) RETURNING id"
                ),
                {"o": owner, "obj": f"job {i}"},
            )
            jid = await conn.scalar(
                text("INSERT INTO jobs (task_id, state) VALUES (:t, 'queued') RETURNING id"),
                {"t": tid},
            )
            assert isinstance(jid, uuid.UUID)
            ids.append(jid)
    return ids


async def _drain(engine: AsyncEngine, worker_id: str) -> set[uuid.UUID]:
    seen: set[uuid.UUID] = set()
    while True:
        async with engine.begin() as conn:
            job = await lease_job(conn, worker_id)
        if job is None:
            return seen
        assert job.leased_by.split("#")[0] == worker_id
        seen.add(job.id)


async def test_two_workers_never_lease_same_job(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    all_ids = set(await _seed_jobs(admin_engine, 50))
    a, b = await asyncio.gather(_drain(worker_engine, "w-a"), _drain(worker_engine, "w-b"))
    assert a.isdisjoint(b)
    assert a | b == all_ids
    assert a and b  # both workers got work


async def test_expired_lease_is_reclaimed_with_attempt_increment(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    (jid,) = await _seed_jobs(admin_engine, 1)
    async with worker_engine.begin() as conn:
        first = await lease_job(conn, "w-a", lease_s=-1)  # already expired
    assert first is not None and first.id == jid and first.attempt == 1
    async with worker_engine.begin() as conn:
        second = await lease_job(conn, "w-b")
    assert second is not None and second.id == jid
    assert second.attempt == 2 and second.leased_by.split("#")[0] == "w-b"
    async with worker_engine.begin() as conn:
        assert await lease_job(conn, "w-c") is None  # live lease is not stolen


async def test_heartbeat_by_other_worker_rejected(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    (jid,) = await _seed_jobs(admin_engine, 1)
    async with worker_engine.begin() as conn:
        job = await lease_job(conn, "w-a", lease_s=30)
    assert job is not None
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await heartbeat(conn, jid, "w-b", 30)
    async with worker_engine.begin() as conn:
        until = await heartbeat(conn, jid, "w-a", 120)
    assert until > job.lease_until
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await complete(conn, jid, "w-b")
        await complete(conn, jid, "w-a")
    async with admin_engine.connect() as conn:
        assert await conn.scalar(text("SELECT state FROM jobs WHERE id = :j"), {"j": jid}) == "done"


async def test_fourth_attempt_marks_job_dead_and_task_failed(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    (jid,) = await _seed_jobs(admin_engine, 1)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        async with worker_engine.begin() as conn:
            job = await lease_job(conn, "w-a")
            assert job is not None and job.attempt == attempt
            await fail(conn, jid, "w-a", "boom", retry_in_s=0)
    async with worker_engine.begin() as conn:
        assert await lease_job(conn, "w-a") is None
    async with admin_engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT j.state AS job_state, j.last_error, t.state AS task_state "
                    "FROM jobs j JOIN tasks t ON t.id = j.task_id WHERE j.id = :j"
                ),
                {"j": jid},
            )
        ).one()
        events = (
            (
                await conn.execute(
                    text(
                        "SELECT type FROM task_events WHERE task_id = "
                        "(SELECT task_id FROM jobs WHERE id = :j) ORDER BY seq"
                    ),
                    {"j": jid},
                )
            )
            .scalars()
            .all()
        )
    assert (row.job_state, row.last_error, row.task_state) == ("dead", "boom", "FAILED")
    assert events[-1] == "task.failed"


async def test_failed_attempt_is_retried_after_run_after(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    (jid,) = await _seed_jobs(admin_engine, 1)
    async with worker_engine.begin() as conn:
        assert await lease_job(conn, "w-a") is not None
        await fail(conn, jid, "w-a", "transient", retry_in_s=3600)
    async with worker_engine.begin() as conn:
        assert await lease_job(conn, "w-a") is None  # not due yet
    async with admin_engine.begin() as conn:
        await conn.execute(text("UPDATE jobs SET run_after = now() WHERE id = :j"), {"j": jid})
    async with worker_engine.begin() as conn:
        job = await lease_job(conn, "w-a")
    assert job is not None and job.attempt == 2


async def test_dead_job_on_cancel_requested_task_marks_it_cancelled(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    # CANCEL_REQUESTED -> FAILED is not a legal transition; the task must end CANCELLED.
    (jid,) = await _seed_jobs(admin_engine, 1)
    async with admin_engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE tasks SET state = 'CANCEL_REQUESTED' "
                "WHERE id = (SELECT task_id FROM jobs WHERE id = :j)"
            ),
            {"j": jid},
        )
        await conn.execute(
            text("UPDATE jobs SET attempt = :n WHERE id = :j"), {"n": MAX_ATTEMPTS - 1, "j": jid}
        )
    async with worker_engine.begin() as conn:
        job = await lease_job(conn, "w-a")
        assert job is not None and job.attempt == MAX_ATTEMPTS
        await fail(conn, jid, "w-a", "boom", retry_in_s=0)
    async with admin_engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT j.state AS job_state, t.state AS task_state "
                    "FROM jobs j JOIN tasks t ON t.id = j.task_id WHERE j.id = :j"
                ),
                {"j": jid},
            )
        ).one()
    assert (row.job_state, row.task_state) == ("dead", "CANCELLED")


async def test_a_job_that_kills_its_worker_is_not_retried_for_ever(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """A killed worker never reports a failure: only its lease runs out."""
    (jid,) = await _seed_jobs(admin_engine, 1)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        async with worker_engine.begin() as conn:
            assert not await retire_crashed(conn)
            job = await lease_job(conn, "w-a", lease_s=0)
        assert job is not None and job.attempt == attempt
        await asyncio.sleep(0.01)
    async with worker_engine.begin() as conn:
        assert await lease_job(conn, "w-a") is None
        assert await retire_crashed(conn)
    async with worker_engine.begin() as conn:
        assert not await retire_crashed(conn)
    async with admin_engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT j.state AS job, t.state AS task FROM jobs j "
                    "JOIN tasks t ON t.id = j.task_id WHERE j.id = :j"
                ),
                {"j": jid},
            )
        ).one()
    assert (row.job, row.task) == ("dead", "FAILED")


async def test_an_expired_lease_cannot_be_renewed_completed_or_failed(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """A lease that ran out is not the worker's any more. It may not renew the lease,
    finish the job, or push it back into the queue: the job belongs to nobody until
    the next worker takes it, and then only that worker may write to it."""
    (jid,) = await _seed_jobs(admin_engine, 1)
    async with worker_engine.begin() as conn:
        job = await lease_job(conn, "w-a", lease_s=0)  # the lease is over at once
    assert job is not None
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await heartbeat(conn, jid, "w-a", 30)
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await complete(conn, jid, "w-a")
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await fail(conn, jid, "w-a", "boom", retry_in_s=0)
    async with admin_engine.connect() as conn:
        row = (
            await conn.execute(text("SELECT state, last_error FROM jobs WHERE id = :j"), {"j": jid})
        ).one()
    assert (row.state, row.last_error) == ("leased", None)  # no stale write got in


async def test_a_stale_lease_generation_cannot_write_to_a_re_leased_job(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """The same worker takes a job again after a crash (same hostname:pid). The older
    generation must not be able to renew or finish the newer one: the fence needs the
    lease generation, not the worker id alone."""
    (jid,) = await _seed_jobs(admin_engine, 1)
    async with worker_engine.begin() as conn:
        first = await lease_job(conn, "w-a", lease_s=0)  # attempt 1, over at once
    assert first is not None and first.attempt == 1
    async with worker_engine.begin() as conn:
        second = await lease_job(conn, "w-a")  # the same worker takes it again
    assert second is not None and second.attempt == 2
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await heartbeat(conn, jid, first.leased_by, 30)
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await complete(conn, jid, first.leased_by)
    async with worker_engine.begin() as conn:
        await complete(conn, jid, second.leased_by)  # the live generation still owns it
    async with admin_engine.connect() as conn:
        state = await conn.scalar(text("SELECT state FROM jobs WHERE id = :j"), {"j": jid})
    assert state == "done"


async def test_a_reclaimed_job_is_only_written_by_its_current_holder(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """The old holder of an expired lease is fenced out of the new holder's job."""
    (jid,) = await _seed_jobs(admin_engine, 1)
    async with worker_engine.begin() as conn:
        stale = await lease_job(conn, "w-a", lease_s=0)
    assert stale is not None
    async with worker_engine.begin() as conn:
        fresh = await lease_job(conn, "w-b")
    assert fresh is not None and fresh.attempt == 2
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await complete(conn, jid, stale.leased_by)
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await fail(conn, jid, stale.leased_by, "boom", retry_in_s=0)
    async with admin_engine.connect() as conn:
        row = (
            await conn.execute(text("SELECT state, attempt FROM jobs WHERE id = :j"), {"j": jid})
        ).one()
    assert (row.state, row.attempt) == ("leased", 2)  # the new holder's job is untouched


async def test_a_job_is_completed_once_only(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """Two completions of one job are impossible: the second one is refused."""
    (jid,) = await _seed_jobs(admin_engine, 1)
    async with worker_engine.begin() as conn:
        job = await lease_job(conn, "w-a")
    assert job is not None
    async with worker_engine.begin() as conn:
        await complete(conn, jid, job.leased_by)
    async with worker_engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await complete(conn, jid, job.leased_by)
    async with admin_engine.connect() as conn:
        state = await conn.scalar(text("SELECT state FROM jobs WHERE id = :j"), {"j": jid})
    assert state == "done"


async def test_a_killed_worker_is_retired_once_and_the_task_fails_once(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """A worker that dies never reports a failure: only the expired lease shows it.
    The job is retired after MAX_ATTEMPTS, and the task fails exactly once."""
    (jid,) = await _seed_jobs(admin_engine, 1)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        async with worker_engine.begin() as conn:
            job = await lease_job(conn, "w-a", lease_s=0)
        assert job is not None and job.attempt == attempt
        await asyncio.sleep(0.01)
    async with worker_engine.begin() as conn:
        assert await lease_job(conn, "w-b") is None  # no attempt beyond MAX_ATTEMPTS
        assert await retire_crashed(conn)
        assert not await retire_crashed(conn)  # retired once only
    async with admin_engine.connect() as conn:
        events = (
            (
                await conn.execute(
                    text(
                        "SELECT type FROM task_events WHERE task_id = "
                        "(SELECT task_id FROM jobs WHERE id = :j) ORDER BY seq"
                    ),
                    {"j": jid},
                )
            )
            .scalars()
            .all()
        )
        task_state = await conn.scalar(
            text("SELECT state FROM tasks WHERE id = (SELECT task_id FROM jobs WHERE id = :j)"),
            {"j": jid},
        )
    assert task_state == "FAILED"
    assert events.count("task.failed") == 1


async def test_a_failed_task_does_not_contaminate_the_next_one(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A task that dies mid-run leaves nothing behind that changes the next task:
    no shared counters, no shared receipt, no shared lease."""
    broken = await _seed(admin_engine, "https://fixture.example/")
    run_deps = deps()

    async def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("injected failure")

    monkeypatch.setattr(run_deps.model, "propose_intent", boom)
    assert await run_once(worker_engine, run_deps, "w1")
    assert (
        await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", broken)
    ).state == "RUNNING"

    monkeypatch.undo()  # the next task runs with a working model
    good = await _seed(admin_engine, "https://fixture.example/")
    assert await run_once(worker_engine, run_deps, "w1")
    receipt = await _one(
        admin_engine, "SELECT status, confirmed FROM receipts WHERE task_id = :t", good
    )
    assert receipt.status == "PARTIAL"
    assert len(receipt.confirmed) == 4
    async with admin_engine.connect() as conn:
        broken_receipts = await conn.scalar(
            text("SELECT count(*) FROM receipts WHERE task_id = :t"), {"t": broken}
        )
    assert broken_receipts == 0  # the failed task has no receipt of its own
