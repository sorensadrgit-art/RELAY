"""Durable job queue on the jobs table (ADR 0001). One row per task run; workers
lease with FOR UPDATE SKIP LOCKED and must heartbeat; every write is fenced on the
lease so a worker whose lease was reclaimed cannot touch the job.

The fence has two halves. The lease must still be live (lease_until > now()), so a
worker that lost the lease stops even when nobody has taken the job yet. And the
caller must present the lease it was given: `leased_by` carries the lease
generation next to the worker id ("host:pid#3"), because the worker id alone is
not a fence - the same worker takes a job again after a crash, and the older
generation must not be able to finish the newer one.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from relay_api.domain.events import append_event
from relay_api.domain.states import TERMINAL_STATES, TaskState
from relay_api.domain.tasks import mark_cancelled, set_state

MAX_ATTEMPTS = 3

# The job is only written by the worker that holds it, and only while its lease
# is live. A caller that carries its lease token matches it exactly; a caller that
# knows only the worker id matches its own leases by identity, until it passes the
# token it was given too.
_FENCE = (
    "(leased_by = :w OR left(leased_by, length(CAST(:w AS text)) + 1) = CAST(:w AS text) || '#')"
)


class LeaseLost(Exception):
    """The job is not leased by this worker any more (expired and reclaimed, or done)."""


@dataclass(frozen=True)
class Job:
    id: UUID
    task_id: UUID
    attempt: int
    lease_until: datetime
    leased_by: str


async def lease_job(conn: AsyncConnection, worker_id: str, lease_s: int = 30) -> Job | None:
    row = (
        await conn.execute(
            text(
                "UPDATE jobs SET state = 'leased', "
                "leased_by = CAST(:w AS text) || '#' || (attempt + 1)::text, "
                "lease_until = now() + make_interval(secs => :lease), attempt = attempt + 1 "
                "WHERE id = ("
                "  SELECT id FROM jobs WHERE state IN ('queued', 'leased') "
                "  AND (state = 'queued' OR (lease_until < now() AND attempt < :max)) "
                "  AND run_after <= now() "
                "  ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) "
                "RETURNING id, task_id, attempt, lease_until, leased_by"
            ),
            {"w": worker_id, "lease": lease_s, "max": MAX_ATTEMPTS},
        )
    ).first()
    return None if row is None else Job(**row._mapping)


async def retire_crashed(conn: AsyncConnection) -> bool:
    """End one job whose worker died on its last attempt: a killed worker reports no failure, so
    only the expired lease shows it. The task row is locked first, as in cancel_task."""
    row = (
        await conn.execute(
            text(
                "SELECT t.id AS task_id, j.id FROM jobs j JOIN tasks t ON t.id = j.task_id "
                "WHERE j.state = 'leased' AND j.lease_until < now() AND j.attempt >= :max "
                "LIMIT 1 FOR UPDATE OF t SKIP LOCKED"
            ),
            {"max": MAX_ATTEMPTS},
        )
    ).first()
    if row is None:
        return False
    dead = await conn.execute(
        text(
            "UPDATE jobs SET state = 'dead', last_error = 'WorkerLost' "
            "WHERE id = :j AND state = 'leased' AND lease_until < now() AND attempt >= :max"
        ),
        {"j": row.id, "max": MAX_ATTEMPTS},
    )
    if dead.rowcount != 1:
        return False  # the lease was renewed or the job moved on: nothing was retired
    await fail_task(conn, row.task_id, "WorkerLost")
    return True


async def heartbeat(conn: AsyncConnection, job_id: UUID, worker_id: str, lease_s: int) -> datetime:
    row = (
        await conn.execute(
            text(
                "UPDATE jobs SET lease_until = now() + make_interval(secs => :lease) "  # noqa: S608
                f"WHERE id = :j AND state = 'leased' AND lease_until > now() AND {_FENCE} "
                "RETURNING lease_until"
            ),
            {"lease": lease_s, "j": job_id, "w": worker_id},
        )
    ).first()
    if row is None:
        raise LeaseLost(str(job_id))
    until: datetime = row.lease_until
    return until


async def complete(conn: AsyncConnection, job_id: UUID, worker_id: str) -> None:
    await _fenced_update(conn, job_id, worker_id, "state = 'done'", {})


async def fail(
    conn: AsyncConnection, job_id: UUID, worker_id: str, error: str, retry_in_s: int | None
) -> None:
    """Requeue after retry_in_s, or mark dead (and the task FAILED) once MAX_ATTEMPTS
    is reached or retry_in_s is None."""
    row = (
        await conn.execute(
            text(
                f"SELECT attempt, task_id FROM jobs WHERE id = :j AND state = 'leased' "  # noqa: S608
                f"AND lease_until > now() AND {_FENCE} FOR UPDATE"
            ),
            {"j": job_id, "w": worker_id},
        )
    ).first()
    if row is None:
        raise LeaseLost(str(job_id))
    if retry_in_s is None or row.attempt >= MAX_ATTEMPTS:
        await _fenced_update(
            conn, job_id, worker_id, "state = 'dead', last_error = :err", {"err": error}
        )
        await fail_task(conn, row.task_id, error)
        return
    await _fenced_update(
        conn,
        job_id,
        worker_id,
        "state = 'queued', last_error = :err, run_after = now() + make_interval(secs => :retry)",
        {"err": error, "retry": retry_in_s},
    )


async def fail_task(conn: AsyncConnection, task_id: UUID, error: str) -> None:
    row = (
        await conn.execute(
            text("SELECT state, revision FROM tasks WHERE id = :t FOR UPDATE"), {"t": task_id}
        )
    ).one()
    current = TaskState(row.state)
    if current in TERMINAL_STATES:
        return
    if current == TaskState.CANCEL_REQUESTED:  # FAILED is not reachable from here
        await mark_cancelled(conn, task_id, row.revision)
        return
    await set_state(conn, task_id, current, row.revision, TaskState.FAILED)
    await append_event(conn, task_id, "task.failed", {"code": "JOB_DEAD", "message": error})


async def _fenced_update(
    conn: AsyncConnection, job_id: UUID, worker_id: str, assignments: str, params: dict[str, object]
) -> None:
    # assignments is one of the fixed strings above; values are bound parameters.
    sql = (
        f"UPDATE jobs SET {assignments} WHERE id = :j AND state = 'leased' "  # noqa: S608
        f"AND lease_until > now() AND {_FENCE}"
    )
    result = await conn.execute(text(sql), {**params, "j": job_id, "w": worker_id})
    if result.rowcount != 1:
        raise LeaseLost(str(job_id))
