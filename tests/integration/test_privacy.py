"""POST /v1/privacy/exports and /v1/privacy/deletion-requests (spec §8 privacy):
everything of one owner, and nothing of anyone else."""

import asyncio
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.domain import privacy
from tests.conftest import MintToken
from tests.integration.test_delete_task import CHILD_TABLES, _seed_full
from tests.unit.test_images import png

OWNER_TABLES = ("profiles", "tasks", "idempotency_records", "saved_receipts", "context_artifacts")


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _owner_counts(admin_engine: AsyncEngine, owner: uuid.UUID) -> dict[str, int]:
    out: dict[str, int] = {}
    async with admin_engine.connect() as conn:
        for table in OWNER_TABLES:
            sql = f"SELECT count(*) FROM {table} WHERE owner_id = :o"  # noqa: S608 - fixed names
            out[table] = int((await conn.execute(text(sql), {"o": owner})).scalar_one())
        for table in CHILD_TABLES:
            if table in OWNER_TABLES:
                continue
            sql = (
                f"SELECT count(*) FROM {table} WHERE task_id IN "  # noqa: S608 - fixed names
                "(SELECT id FROM tasks WHERE owner_id = :o)"
            )
            out[table] = int((await conn.execute(text(sql), {"o": owner})).scalar_one())
    return out


async def _audit(admin_engine: AsyncEngine, owner: uuid.UUID, action: str) -> list[Any]:
    async with admin_engine.connect() as conn:
        return list(
            (
                await conn.execute(
                    text("SELECT meta FROM audit_events WHERE actor = :a AND action = :x"),
                    {"a": str(owner), "x": action},
                )
            ).all()
        )


async def _seed_owner(
    api_client: httpx.AsyncClient, admin_engine: AsyncEngine, owner: uuid.UUID, token: str
) -> list[uuid.UUID]:
    """Two finished tasks (each with every child row) plus one pending screenshot."""
    ids = [await _seed_full(admin_engine, owner, "PARTIAL") for _ in range(2)]
    r = await api_client.post(
        "/v1/contexts", content=png(), headers={**_auth(token), "Content-Type": "image/png"}
    )
    assert r.status_code == 201
    return ids


async def test_export_contains_exactly_the_owners_data(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    token_a, token_b = mint_token(a), mint_token(b)
    a_ids = await _seed_owner(api_client, admin_engine, a, token_a)
    b_ids = await _seed_owner(api_client, admin_engine, b, token_b)

    r = await api_client.post("/v1/privacy/exports", headers=_auth(token_a))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["profile"]["owner_id"] == str(a) and body["profile"]["preferences"] == {}
    exported = {t["task"]["id"] for t in body["tasks"]}
    assert exported == {str(i) for i in a_ids}
    assert exported.isdisjoint({str(i) for i in b_ids})
    one = body["tasks"][0]
    assert one["receipt"]["status"] == "PARTIAL" and one["saved_at"]
    assert one["usage"]["tool_actions"] == 0
    assert [e["type"] for e in one["events"]][:2] == ["task.received", "task.queued"]
    assert one["tool_actions"][0]["tool"] == "fetch"
    assert one["evidence"][0]["url"] == "https://fixture.example/"
    artifacts = [c for t in body["tasks"] for c in t["context_artifacts"]]
    assert len(artifacts) == 2 and len(body["context_artifacts"]) == 1  # 2 attached, 1 pending
    assert "bytes" not in r.text
    (meta,) = [m for (m,) in await _audit(admin_engine, a, "privacy.export")]
    assert meta["tasks"] == 2 and meta["context_artifacts"] == 3


async def test_deletion_refused_while_a_task_is_live(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    a = uuid.uuid4()
    token = mint_token(a)
    await _seed_owner(api_client, admin_engine, a, token)
    await _seed_full(admin_engine, a, "RUNNING")
    before = await _owner_counts(admin_engine, a)
    r = await api_client.post("/v1/privacy/deletion-requests", headers=_auth(token))
    assert r.status_code == 409
    assert r.json()["code"] == "TASK_ACTIVE"
    assert await _owner_counts(admin_engine, a) == before
    assert await _audit(admin_engine, a, "privacy.delete") == []


async def test_deletion_removes_everything_of_one_owner_only(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    token_a, token_b = mint_token(a), mint_token(b)
    await _seed_owner(api_client, admin_engine, a, token_a)
    await _seed_owner(api_client, admin_engine, b, token_b)
    b_before = await _owner_counts(admin_engine, b)

    r = await api_client.post("/v1/privacy/deletion-requests", headers=_auth(token_a))
    assert r.status_code == 202, r.text
    assert r.json() == {
        "status": "completed",
        "deleted": {"tasks": 2, "context_artifacts": 3, "saved_receipts": 2},
    }
    assert all(n == 0 for n in (await _owner_counts(admin_engine, a)).values())
    assert await _owner_counts(admin_engine, b) == b_before
    assert (await api_client.get("/v1/tasks", headers=_auth(token_a))).json()["items"] == []
    (meta,) = [m for (m,) in await _audit(admin_engine, a, "privacy.delete")]
    assert meta == {"tasks": 2, "context_artifacts": 3, "saved_receipts": 2}


async def test_deletion_waits_for_an_in_flight_task_creation(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    """create_task holds the profile row while it inserts; deletion must queue behind it
    and then see the new task (409), not race past it and delete a profile with a task."""
    owner = uuid.uuid4()
    token = mint_token(owner)
    async with admin_engine.begin() as conn:
        await conn.execute(text("INSERT INTO profiles (owner_id) VALUES (:o)"), {"o": owner})
    async with admin_engine.connect() as creating:
        await creating.begin()
        await creating.execute(
            text("SELECT owner_id FROM profiles WHERE owner_id = :o FOR UPDATE"), {"o": owner}
        )
        await creating.execute(
            text(
                "INSERT INTO tasks (owner_id, state, objective, budget, revision) "
                "VALUES (:o, 'QUEUED', 'x', '{}'::jsonb, 1)"
            ),
            {"o": owner},
        )
        request = asyncio.create_task(
            api_client.post("/v1/privacy/deletion-requests", headers=_auth(token))
        )
        await asyncio.sleep(0.5)
        assert not request.done()
        await creating.commit()
    r = await request
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "TASK_ACTIVE"
    assert (await _owner_counts(admin_engine, owner))["tasks"] == 1


async def test_an_export_is_one_moment_in_time(
    api_client: httpx.AsyncClient,
    mint_token: MintToken,
    admin_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A receipt deleted (or written) between two queries must not split task and receipt."""
    me = uuid.uuid4()
    tid = await _seed_full(admin_engine, me, "PARTIAL")
    real = privacy._rows

    async def then_change(conn: Any, sql: str, **params: Any) -> Any:
        rows = await real(conn, sql, **params)
        if " FROM tasks " in sql:
            async with admin_engine.begin() as other:
                await other.execute(text("DELETE FROM receipts WHERE task_id = :t"), {"t": tid})
        return rows

    monkeypatch.setattr(privacy, "_rows", then_change)
    r = await api_client.post("/v1/privacy/exports", headers=_auth(mint_token(me)))
    assert r.status_code == 200, r.text
    [task] = r.json()["tasks"]
    assert task["task"]["state"] == "PARTIAL" and task["receipt"] is not None
