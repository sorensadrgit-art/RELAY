"""One owner's data, exported whole or removed whole (spec §8). Both run inside
one owner transaction, so RLS scopes every statement to that owner."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from relay_api.domain.limits import tasks_today
from relay_api.domain.states import LIVE_STATES
from relay_api.errors import ApiError
from relay_api.schemas import DeletionRead, ExportRead

_ARTIFACT = "id, media_type, byte_size, width, height, created_at, expires_at"


async def _rows(conn: AsyncConnection, sql: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in (await conn.execute(text(sql), params)).all()]


async def _audit(conn: AsyncConnection, owner_id: UUID, action: str, meta: dict[str, int]) -> None:
    await conn.execute(
        text(
            "INSERT INTO audit_events (actor, action, target, meta) "
            "VALUES (:a, :x, :a, CAST(:m AS jsonb))"
        ),
        {"a": str(owner_id), "x": action, "m": json.dumps(meta)},
    )


async def export(conn: AsyncConnection, owner_id: UUID) -> ExportRead:
    await conn.execute(
        text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner_id}
    )
    (profile,) = await _rows(
        conn,
        "SELECT owner_id, created_at, preferences FROM profiles WHERE owner_id = :o",
        o=owner_id,
    )
    tasks = []
    for task in await _rows(
        conn,
        "SELECT id, state, objective, intent, revision, created_at, updated_at FROM tasks "
        "ORDER BY created_at, id",
    ):
        t = task["id"]
        receipts = await _rows(
            conn,
            "SELECT task_id, status, confirmed, uncertain, missing, next_action, created_at "
            "FROM receipts WHERE task_id = :t",
            t=t,
        )
        usage = await _rows(
            conn,
            "SELECT tool_actions, model_input_tokens, model_output_tokens, est_cost_cents, "
            "updated_at FROM usage_ledger WHERE task_id = :t",
            t=t,
        )
        saved = await _rows(conn, "SELECT saved_at FROM saved_receipts WHERE task_id = :t", t=t)
        tasks.append(
            {
                "task": task,
                "intent": task.pop("intent"),
                "events": await _rows(
                    conn,
                    "SELECT seq, type, at, payload FROM task_events WHERE task_id = :t "
                    "ORDER BY seq",
                    t=t,
                ),
                "tool_actions": await _rows(
                    conn,
                    "SELECT seq, tool, request, state, result FROM tool_actions "
                    "WHERE task_id = :t ORDER BY seq",
                    t=t,
                ),
                "evidence": await _rows(
                    conn,
                    "SELECT id, url, retrieved_at, excerpt, doc_sha256, source_quality "
                    "FROM evidence WHERE task_id = :t ORDER BY created_at",
                    t=t,
                ),
                "receipt": receipts[0] if receipts else None,
                "usage": usage[0] if usage else None,
                "saved_at": saved[0]["saved_at"] if saved else None,
                "context_artifacts": await _rows(
                    conn,
                    f"SELECT {_ARTIFACT} FROM context_artifacts WHERE task_id = :t",  # noqa: S608
                    t=t,
                ),
            }
        )
    pending = await _rows(
        conn,
        f"SELECT {_ARTIFACT} FROM context_artifacts WHERE task_id IS NULL",  # noqa: S608
    )
    result = ExportRead.model_validate(
        {
            "exported_at": datetime.now(UTC),
            "profile": profile,
            "tasks": tasks,
            "context_artifacts": pending,
            "tasks_today": await tasks_today(conn, owner_id),
        }
    )
    counts = {
        "tasks": len(tasks),
        "context_artifacts": len(pending) + sum(len(t["context_artifacts"]) for t in tasks),
    }
    await _audit(conn, owner_id, "privacy.export", counts)
    return result


async def delete_everything(conn: AsyncConnection, owner_id: UUID) -> DeletionRead:
    # Same mutex as create_task: an in-flight creation commits before we count live tasks.
    await conn.execute(
        text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner_id}
    )
    await conn.execute(
        text("SELECT owner_id FROM profiles WHERE owner_id = :o FOR UPDATE"), {"o": owner_id}
    )
    live = await conn.scalar(
        text("SELECT count(*) FROM tasks WHERE state = ANY(:live)"),
        {"live": [s.value for s in LIVE_STATES]},
    )
    if int(live or 0):
        raise ApiError(409, "TASK_ACTIVE", "Stop every running task before deleting your data")
    deleted: dict[str, int] = {}
    # Order matters only for the counts: saved and artifacts would otherwise cascade away.
    for table in ("saved_receipts", "context_artifacts", "tasks"):
        result = await conn.execute(text(f"DELETE FROM {table}"))  # noqa: S608 - fixed names
        deleted[table] = int(result.rowcount)
    await conn.execute(text("DELETE FROM idempotency_records"))
    await conn.execute(text("DELETE FROM profiles"))
    await _audit(conn, owner_id, "privacy.delete", deleted)
    return DeletionRead(status="completed", deleted=deleted)
