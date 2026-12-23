"""DELETE /v1/tasks/{id}: a finished task and every row that hangs off it (spec §8)."""

import json
import uuid

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.conftest import MintToken
from tests.integration.slice import seed_queued

CHILD_TABLES = (
    "task_events",
    "jobs",
    "tool_actions",
    "evidence",
    "receipts",
    "usage_ledger",
    "idempotency_records",
    "saved_receipts",
    "context_artifacts",
)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _seed_full(admin_engine: AsyncEngine, owner: uuid.UUID, state: str) -> uuid.UUID:
    """A task with at least one row in each of the nine child tables (two task events)."""
    task_id = await seed_queued(admin_engine, owner)
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("UPDATE tasks SET state = :s WHERE id = :t"), {"s": state, "t": task_id}
        )
        action_id = await conn.scalar(
            text(
                "INSERT INTO tool_actions (task_id, seq, tool, request, state) "
                "VALUES (:t, 1, 'fetch', '{}'::jsonb, 'COMPLETED') RETURNING id"
            ),
            {"t": task_id},
        )
        await conn.execute(
            text(
                "INSERT INTO evidence (task_id, tool_action_id, url, retrieved_at, excerpt, "
                "doc_sha256, source_quality) VALUES (:t, :a, 'https://fixture.example/', now(), "
                "'x', repeat('0', 64), 'OFFICIAL')"
            ),
            {"t": task_id, "a": action_id},
        )
        await conn.execute(
            text("INSERT INTO receipts (task_id, status) VALUES (:t, 'PARTIAL')"), {"t": task_id}
        )
        await conn.execute(text("INSERT INTO usage_ledger (task_id) VALUES (:t)"), {"t": task_id})
        await conn.execute(
            text(
                "INSERT INTO idempotency_records (owner_id, key, payload_sha256, task_id) "
                "VALUES (:o, :k, repeat('a', 64), :t)"
            ),
            {"o": owner, "k": f"key-{task_id}", "t": task_id},
        )
        await conn.execute(
            text("INSERT INTO saved_receipts (owner_id, task_id) VALUES (:o, :t)"),
            {"o": owner, "t": task_id},
        )
        await conn.execute(
            text(
                "INSERT INTO context_artifacts (owner_id, task_id, media_type, byte_size, width, "
                "height, bytes) VALUES (:o, :t, 'image/png', 1, 1, 1, '\\\\x00'::bytea)"
            ),
            {"o": owner, "t": task_id},
        )
    return task_id


async def _counts(admin_engine: AsyncEngine, task_id: uuid.UUID) -> dict[str, int]:
    out: dict[str, int] = {}
    async with admin_engine.connect() as conn:
        out["tasks"] = int(
            (
                await conn.execute(text("SELECT count(*) FROM tasks WHERE id = :t"), {"t": task_id})
            ).scalar_one()
        )
        for table in CHILD_TABLES:
            sql = f"SELECT count(*) FROM {table} WHERE task_id = :t"  # noqa: S608 - fixed names
            out[table] = int((await conn.execute(text(sql), {"t": task_id})).scalar_one())
    return out


async def test_delete_finished_task_removes_every_row(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    token = mint_token(owner)
    task_id = await _seed_full(admin_engine, owner, "PARTIAL")
    assert all(n >= 1 for n in (await _counts(admin_engine, task_id)).values())
    r = await api_client.delete(f"/v1/tasks/{task_id}", headers=_auth(token))
    assert r.status_code == 204, r.text
    assert all(n == 0 for n in (await _counts(admin_engine, task_id)).values())
    listed = await api_client.get("/v1/tasks", headers=_auth(token))
    assert listed.json()["items"] == []
    assert (
        await api_client.delete(f"/v1/tasks/{task_id}", headers=_auth(token))
    ).status_code == 404


async def test_delete_live_task_is_refused(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    task_id = await _seed_full(admin_engine, owner, "RUNNING")
    r = await api_client.delete(f"/v1/tasks/{task_id}", headers=_auth(mint_token(owner)))
    assert r.status_code == 409
    assert r.json()["code"] == "TASK_ACTIVE"
    assert all(n >= 1 for n in (await _counts(admin_engine, task_id)).values())


async def test_delete_other_owners_task_is_not_found(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    task_id = await _seed_full(admin_engine, uuid.uuid4(), "VERIFIED")
    r = await api_client.delete(f"/v1/tasks/{task_id}", headers=_auth(mint_token()))
    assert r.status_code == 404
    assert all(n >= 1 for n in (await _counts(admin_engine, task_id)).values())
    assert json.loads(r.text)["code"] == "NOT_FOUND"
