"""The worker finishes a job with its own lease token (MC-P2, main.py follow-up).

main.py passed the bare worker id to complete() and fail(). The worker id is per
process, not per lease, so the fence fell back to identity: a stale generation of
the same worker could still finish or requeue a job that a newer generation held.
These two tests drive main.run_once() and say what must not happen.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_worker import main as worker_main
from relay_worker.main import run_once
from relay_worker.queue import lease_job

from .test_orchestrator import _one, _seed, deps

WORKER = "w1"


async def _steal_the_lease(worker_engine: AsyncEngine, tid: object) -> None:
    """The lease runs out and the same worker takes the job again: a new generation."""
    async with worker_engine.begin() as conn:
        await conn.execute(
            text("UPDATE jobs SET lease_until = now() - interval '1 second' WHERE task_id = :t"),
            {"t": tid},
        )
        again = await lease_job(conn, WORKER, lease_s=30)
    assert again is not None
    assert again.leased_by == "w1#2", again.leased_by


async def test_a_stale_generation_cannot_complete_the_job(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The job was taken again while the worker was busy: the old generation may not finish it."""
    tid = await _seed(admin_engine, "https://fixture.example/")

    async def steal_then_return(engine: object, job: object, d: object, cancel: object) -> None:
        await _steal_the_lease(worker_engine, tid)

    monkeypatch.setattr(worker_main, "run_job", steal_then_return)
    assert await run_once(worker_engine, deps(), WORKER)
    job = await _one(admin_engine, "SELECT state, leased_by FROM jobs WHERE task_id = :t", tid)
    assert job.state == "leased", job.state
    assert job.leased_by == "w1#2", job.leased_by


async def test_a_stale_generation_cannot_fail_the_job(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same for the failure path: the old generation may not requeue or kill the job."""
    tid = await _seed(admin_engine, "https://fixture.example/")

    async def steal_then_break(engine: object, job: object, d: object, cancel: object) -> None:
        await _steal_the_lease(worker_engine, tid)
        raise RuntimeError("injected failure")

    monkeypatch.setattr(worker_main, "run_job", steal_then_break)
    assert await run_once(worker_engine, deps(), WORKER)
    job = await _one(
        admin_engine, "SELECT state, leased_by, last_error FROM jobs WHERE task_id = :t", tid
    )
    assert job.state == "leased", job.state
    assert job.leased_by == "w1#2", job.leased_by
    assert job.last_error is None, job.last_error
