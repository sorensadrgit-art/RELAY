"""Task creation: one transaction, owner-scoped by RLS, serialized per owner."""

from typing import cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from relay_api.auth import Principal
from relay_api.domain.events import append_event
from relay_api.domain.idempotency import (
    Existing,
    Mismatch,
    claim_idempotency,
    payload_sha256,
    record_idempotency,
)
from relay_api.domain.states import LIVE_STATES, TaskState, transition
from relay_api.errors import ApiError
from relay_api.schemas import TaskCreate, TaskRead

_LIVE = ", ".join(f"'{s}'" for s in sorted(LIVE_STATES))


async def read_task(conn: AsyncConnection, task_id: UUID) -> TaskRead | None:
    row = (
        await conn.execute(
            text(
                "SELECT id, state, objective, revision, created_at, updated_at "
                "FROM tasks WHERE id = :t"
            ),
            {"t": task_id},
        )
    ).first()
    return None if row is None else TaskRead.model_validate(dict(row._mapping))


async def create_task(
    conn: AsyncConnection, principal: Principal, body: TaskCreate, idempotency_key: str
) -> TaskRead:
    owner = principal.owner_id
    # The profile row is the per-owner mutex: idempotency replay and the active-task
    # limit are both decided while holding it, so concurrent POSTs serialize.
    await conn.execute(
        text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner}
    )
    await conn.execute(
        text("SELECT owner_id FROM profiles WHERE owner_id = :o FOR UPDATE"), {"o": owner}
    )

    digest = payload_sha256(body)
    claim = await claim_idempotency(conn, owner, idempotency_key, digest)
    if isinstance(claim, Mismatch):
        raise ApiError(
            422,
            "IDEMPOTENCY_PAYLOAD_MISMATCH",
            "Idempotency-Key was already used with a different payload",
        )
    if isinstance(claim, Existing):
        return await _read_or_404(conn, claim.task_id)

    active = await conn.scalar(
        text(f"SELECT count(*) FROM tasks WHERE owner_id = :o AND state IN ({_LIVE})"),  # noqa: S608
        {"o": owner},
    )
    if active:
        raise ApiError(409, "ACTIVE_TASK_LIMIT", "You already have an active task")

    inserted = await conn.execute(
        text(
            "INSERT INTO tasks (owner_id, state, objective, budget) "
            "VALUES (:o, :s, :obj, CAST(:budget AS jsonb)) RETURNING id"
        ),
        {"o": owner, "s": TaskState.RECEIVED, "obj": body.objective, "budget": "{}"},
    )
    task_id = cast(UUID, inserted.scalar_one())
    await append_event(conn, task_id, "task.received", {"objective": body.objective})
    await conn.execute(
        text("INSERT INTO jobs (task_id, state) VALUES (:t, 'queued')"), {"t": task_id}
    )
    await set_state(conn, task_id, TaskState.RECEIVED, 0, TaskState.QUEUED)
    await append_event(conn, task_id, "task.queued", {})
    await record_idempotency(conn, owner, idempotency_key, digest, task_id)
    return await _read_or_404(conn, task_id)


async def _read_or_404(conn: AsyncConnection, task_id: UUID) -> TaskRead:
    task = await read_task(conn, task_id)
    if task is None:
        raise ApiError(404, "NOT_FOUND", "Task not found")
    return task


async def set_state(
    conn: AsyncConnection, task_id: UUID, current: TaskState, revision: int, target: TaskState
) -> None:
    """Guarded transition: legal per the state table, and fenced on (state, revision)
    so a stale writer updates zero rows and aborts instead of overwriting."""
    transition(current, target)
    result = await conn.execute(
        text(
            "UPDATE tasks SET state = :target, revision = revision + 1, updated_at = now() "
            "WHERE id = :t AND state = :current AND revision = :rev"
        ),
        {"target": target, "t": task_id, "current": current, "rev": revision},
    )
    if result.rowcount != 1:
        raise StaleTask(task_id, current, revision)


class StaleTask(Exception):
    def __init__(self, task_id: UUID, state: TaskState, revision: int) -> None:
        super().__init__(f"task {task_id} is no longer {state}@{revision}")
