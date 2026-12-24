"""Task creation and reads: owner-scoped by RLS, creation serialized per owner."""

import base64
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from relay_api.auth import Principal
from relay_api.domain.contexts import attach, purge_for_task
from relay_api.domain.events import append_event
from relay_api.domain.flags import read_flags
from relay_api.domain.idempotency import (
    Existing,
    Mismatch,
    claim_idempotency,
    payload_sha256,
    record_idempotency,
)
from relay_api.domain.states import (
    CANCELLABLE_STATES,
    LIVE_STATES,
    TERMINAL_STATES,
    TaskState,
    transition,
)
from relay_api.errors import ApiError
from relay_api.schemas import CancellationRead, TaskCreate, TaskInput, TaskList, TaskRead

_LIVE = ", ".join(f"'{s}'" for s in sorted(LIVE_STATES))


async def read_task(conn: AsyncConnection, task_id: UUID) -> TaskRead | None:
    row = (
        await conn.execute(
            text(f"SELECT {_COLUMNS} FROM tasks WHERE id = :t"),  # noqa: S608
            {"t": task_id},
        )
    ).first()
    return None if row is None else TaskRead.model_validate(dict(row._mapping))


_COLUMNS = (
    "id, state, objective, revision, created_at, updated_at, "
    "EXISTS (SELECT 1 FROM saved_receipts s WHERE s.task_id = tasks.id) AS saved"
)


def encode_cursor(created_at: datetime, task_id: UUID) -> str:
    raw = f"{created_at.isoformat()}|{task_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        created_at, task_id = base64.urlsafe_b64decode(padded).decode().split("|", 1)
        return datetime.fromisoformat(created_at), UUID(task_id)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ApiError(422, "VALIDATION_ERROR", "cursor is invalid") from exc


async def list_tasks(
    conn: AsyncConnection,
    owner_id: UUID,
    state: TaskState | None,
    cursor: str | None,
    limit: int,
) -> TaskList:
    """Keyset pagination on (created_at DESC, id DESC); the index
    tasks_owner_created_idx has exactly this order."""
    where = ["owner_id = :o"]
    params: dict[str, object] = {"o": owner_id, "n": limit + 1}
    if state is not None:
        where.append("state = :state")
        params["state"] = state
    if cursor is not None:
        params["c_at"], params["c_id"] = decode_cursor(cursor)
        where.append("(created_at, id) < (:c_at, :c_id)")
    # Fragments are fixed strings; every value is a bound parameter.
    sql = (
        f"SELECT {_COLUMNS} FROM tasks WHERE {' AND '.join(where)} "  # noqa: S608
        "ORDER BY created_at DESC, id DESC LIMIT :n"
    )
    rows = (await conn.execute(text(sql), params)).all()
    items = [TaskRead.model_validate(dict(r._mapping)) for r in rows[:limit]]
    next_cursor = encode_cursor(items[-1].created_at, items[-1].id) if len(rows) > limit else None
    return TaskList(items=items, next_cursor=next_cursor)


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

    if not (await read_flags(conn))["tasks.accept"]:
        raise ApiError(503, "SERVICE_PAUSED", "RELAY is not taking new requests right now.")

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
    await attach(conn, task_id, body.context_artifact_ids)  # 422 rolls the task back
    # Context travels in the outbox payload; the worker reads it from there.
    await append_event(conn, task_id, "task.received", body.model_dump(mode="json"))
    await conn.execute(
        text("INSERT INTO jobs (task_id, state) VALUES (:t, 'queued')"), {"t": task_id}
    )
    await set_state(conn, task_id, TaskState.RECEIVED, 0, TaskState.QUEUED)
    await append_event(conn, task_id, "task.queued", {})
    await record_idempotency(conn, owner, idempotency_key, digest, task_id)
    return await _read_or_404(conn, task_id)


async def receive_input(conn: AsyncConnection, task_id: UUID, body: TaskInput) -> TaskRead:
    """Answer a clarification: only legal in NEEDS_INPUT; re-queues the job."""
    row = (
        await conn.execute(
            text("SELECT state, revision FROM tasks WHERE id = :t FOR UPDATE"), {"t": task_id}
        )
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Task not found")
    if TaskState(row.state) is not TaskState.NEEDS_INPUT:
        raise ApiError(409, "NOT_AWAITING_INPUT", "The task is not waiting for input")
    await append_event(conn, task_id, "task.input_received", {"answer": body.answer})
    await set_state(conn, task_id, TaskState.NEEDS_INPUT, int(row.revision), TaskState.QUEUED)
    await append_event(conn, task_id, "task.queued", {})
    await conn.execute(
        text(
            "UPDATE jobs SET state = 'queued', attempt = 0, leased_by = NULL, lease_until = NULL, "
            "run_after = now() WHERE task_id = :t"
        ),
        {"t": task_id},
    )
    return await _read_or_404(conn, task_id)


async def cancel_task(conn: AsyncConnection, task_id: UUID) -> CancellationRead:
    """Ask for cancellation. Idempotent while CANCEL_REQUESTED. When no worker holds
    the job the task is finalised here; otherwise the worker finalises on its next
    revocation check."""
    row = (
        await conn.execute(
            text("SELECT state, revision FROM tasks WHERE id = :t FOR UPDATE"), {"t": task_id}
        )
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Task not found")
    current, revision = TaskState(row.state), int(row.revision)
    if current is TaskState.CANCEL_REQUESTED:
        at = await conn.scalar(
            text(
                "SELECT at FROM task_events WHERE task_id = :t AND type = 'task.cancel_requested' "
                "ORDER BY seq DESC LIMIT 1"
            ),
            {"t": task_id},
        )
        return CancellationRead(state=current, acknowledged_at=cast(datetime, at))
    if current not in CANCELLABLE_STATES:
        raise ApiError(409, "NOT_CANCELLABLE", "The task has already finished")
    await set_state(conn, task_id, current, revision, TaskState.CANCEL_REQUESTED)
    seq = await append_event(conn, task_id, "task.cancel_requested", {})
    acknowledged_at = await conn.scalar(
        text("SELECT at FROM task_events WHERE task_id = :t AND seq = :s"), {"t": task_id, "s": seq}
    )
    job_states = (
        await conn.execute(
            text("SELECT state FROM jobs WHERE task_id = :t FOR UPDATE"), {"t": task_id}
        )
    ).scalars()
    leased = "leased" in set(job_states)
    state = TaskState.CANCEL_REQUESTED
    if not leased:  # nobody is running it: finish here and retire the job
        await mark_cancelled(conn, task_id, revision + 1)
        await conn.execute(
            text("UPDATE jobs SET state = 'done' WHERE task_id = :t AND state <> 'done'"),
            {"t": task_id},
        )
        state = TaskState.CANCELLED
    return CancellationRead(state=state, acknowledged_at=cast(datetime, acknowledged_at))


async def delete_task(conn: AsyncConnection, task_id: UUID) -> None:
    """Remove a finished task; every child row goes with it by FK cascade."""
    row = (
        await conn.execute(text("SELECT state FROM tasks WHERE id = :t FOR UPDATE"), {"t": task_id})
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Task not found")
    if TaskState(row.state) in LIVE_STATES:
        raise ApiError(409, "TASK_ACTIVE", "Stop the task before deleting it")
    await conn.execute(text("DELETE FROM tasks WHERE id = :t"), {"t": task_id})


async def mark_cancelled(conn: AsyncConnection, task_id: UUID, revision: int) -> None:
    """CANCEL_REQUESTED -> CANCELLED with its terminal event. Shared by the API (idle
    tasks) and the worker (tasks it was running)."""
    await set_state(conn, task_id, TaskState.CANCEL_REQUESTED, revision, TaskState.CANCELLED)
    await append_event(conn, task_id, "task.cancelled", {"status": "CANCELLED"})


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
    if target in TERMINAL_STATES:  # screenshots live exactly as long as their task
        await purge_for_task(conn, task_id)


class StaleTask(Exception):
    def __init__(self, task_id: UUID, state: TaskState, revision: int) -> None:
        super().__init__(f"task {task_id} is no longer {state}@{revision}")
