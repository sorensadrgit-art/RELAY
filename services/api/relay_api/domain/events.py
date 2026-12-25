"""task_events is the outbox: every state change appends its event in the same
transaction. seq is per task, 1-based and gapless (ADR 0003). State-change events
are named task.<state lower-case>, so a terminal state is recognisable by type."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from relay_api.db import owner_transaction
from relay_api.domain.states import TERMINAL_STATES
from relay_api.schemas import TaskEventRead

TERMINAL_EVENT_TYPES = frozenset(f"task.{s.lower()}" for s in TERMINAL_STATES)
KEEPALIVE_S = 10.0
POLL_S = 0.5
STREAM_BATCH = 500


async def append_event(
    conn: AsyncConnection, task_id: UUID, type: str, payload: dict[str, Any]
) -> int:
    # Lock the task row so two writers cannot compute the same next seq.
    await conn.execute(text("SELECT id FROM tasks WHERE id = :t FOR UPDATE"), {"t": task_id})
    result = await conn.execute(
        text(
            "INSERT INTO task_events (task_id, seq, type, payload) "
            "SELECT :t, COALESCE(MAX(seq), 0) + 1, :type, CAST(:payload AS jsonb) "
            "FROM task_events WHERE task_id = :t RETURNING seq"
        ),
        {"t": task_id, "type": type, "payload": json.dumps(payload)},
    )
    return int(result.scalar_one())


async def list_events(
    conn: AsyncConnection, task_id: UUID, after: int, limit: int
) -> list[TaskEventRead]:
    rows = await conn.execute(
        text(
            "SELECT seq, type, at, payload FROM task_events "
            "WHERE task_id = :t AND seq > :after ORDER BY seq LIMIT :n"
        ),
        {"t": task_id, "after": after, "n": limit},
    )
    return [TaskEventRead.model_validate(dict(r._mapping)) for r in rows]


def format_sse(event: TaskEventRead) -> str:
    return f"id: {event.seq}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"


async def event_stream(
    engine: AsyncEngine, owner_id: UUID, task_id: UUID, after: int
) -> AsyncIterator[str]:
    """Poll for new events; keepalive comment while idle; end after a terminal event."""
    last = after
    last_sent = time.monotonic()
    while True:
        async with owner_transaction(engine, owner_id) as conn:
            # State first: a task that ends between the two reads still has its event to send.
            state = await conn.scalar(text("SELECT state FROM tasks WHERE id = :t"), {"t": task_id})
            batch = await list_events(conn, task_id, last, STREAM_BATCH)
        if not batch and (state is None or state in TERMINAL_STATES):
            return  # deleted, or the client has already seen the last event
        for event in batch:
            yield format_sse(event)
            last = event.seq
            last_sent = time.monotonic()
            if event.type in TERMINAL_EVENT_TYPES:
                return
        if time.monotonic() - last_sent >= KEEPALIVE_S:
            yield ": keepalive\n\n"
            last_sent = time.monotonic()
        await asyncio.sleep(POLL_S)
