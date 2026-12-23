"""task_events is the outbox: every state change appends its event in the same
transaction. seq is per task, 1-based and gapless (ADR 0003)."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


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
