import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from relay_api.db import owner_transaction

OWNER_A = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
OWNER_B = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")


async def _seed_task(admin_engine: AsyncEngine, owner: uuid.UUID) -> uuid.UUID:
    task_id = uuid.uuid4()
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner}
        )
        await conn.execute(
            text(
                "INSERT INTO tasks (id, owner_id, state, objective, budget) "
                "VALUES (:id, :o, 'QUEUED', 'seed', '{}'::jsonb)"
            ),
            {"id": task_id, "o": owner},
        )
    return task_id


async def _count_tasks(conn) -> int:  # type: ignore[no-untyped-def]
    return int((await conn.execute(text("SELECT count(*) FROM tasks"))).scalar_one())


async def test_wrong_owner_sees_zero_tasks_via_raw_sql(
    admin_engine: AsyncEngine, api_engine: AsyncEngine
) -> None:
    await _seed_task(admin_engine, OWNER_A)
    async with owner_transaction(api_engine, OWNER_B) as conn:
        assert await _count_tasks(conn) == 0
    async with owner_transaction(api_engine, OWNER_A) as conn:
        assert await _count_tasks(conn) == 1


async def test_missing_owner_setting_fails_closed(
    admin_engine: AsyncEngine, api_engine: AsyncEngine
) -> None:
    await _seed_task(admin_engine, OWNER_A)
    async with api_engine.begin() as conn:
        assert await _count_tasks(conn) == 0


async def test_malformed_owner_setting_raises(
    admin_engine: AsyncEngine, api_engine: AsyncEngine
) -> None:
    await _seed_task(admin_engine, OWNER_A)
    async with api_engine.begin() as conn:
        await conn.execute(text("SELECT set_config('app.owner_id', 'not-a-uuid', true)"))
        with pytest.raises(DBAPIError):
            await _count_tasks(conn)


async def test_pooled_connection_reuse_does_not_leak_owner(
    admin_engine: AsyncEngine, api_url: str
) -> None:
    await _seed_task(admin_engine, OWNER_A)
    engine = create_async_engine(api_url, pool_size=1, max_overflow=0)
    try:
        async with owner_transaction(engine, OWNER_A) as conn:
            assert await _count_tasks(conn) == 1
        async with engine.begin() as conn:
            assert await _count_tasks(conn) == 0
    finally:
        await engine.dispose()


async def test_api_cannot_insert_task_for_another_owner(
    admin_engine: AsyncEngine, api_engine: AsyncEngine
) -> None:
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO profiles (owner_id) VALUES (:a), (:b)"), {"a": OWNER_A, "b": OWNER_B}
        )
    with pytest.raises(DBAPIError, match="row-level security"):
        async with owner_transaction(api_engine, OWNER_A) as conn:
            await conn.execute(
                text(
                    "INSERT INTO tasks (owner_id, state, objective, budget) "
                    "VALUES (:o, 'QUEUED', 'x', '{}'::jsonb)"
                ),
                {"o": OWNER_B},
            )


@pytest.mark.parametrize(
    "statement",
    [
        "SET ROLE relay_worker",
        "ALTER TABLE tasks DISABLE ROW LEVEL SECURITY",
        "ALTER ROLE relay_api BYPASSRLS",
        "DROP POLICY tasks_api_owner ON tasks",
    ],
)
async def test_api_role_cannot_bypass_rls(api_engine: AsyncEngine, statement: str) -> None:
    with pytest.raises(ProgrammingError):
        async with api_engine.begin() as conn:
            await conn.execute(text(statement))


async def test_worker_sees_all_tasks_but_not_idempotency_records(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    await _seed_task(admin_engine, OWNER_A)
    await _seed_task(admin_engine, OWNER_B)
    async with worker_engine.begin() as conn:
        assert await _count_tasks(conn) == 2
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with worker_engine.begin() as conn:
            await conn.execute(text("SELECT count(*) FROM idempotency_records"))


async def test_event_seq_pk_rejects_duplicate(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await _seed_task(admin_engine, OWNER_A)
    async with worker_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO task_events (task_id, seq, type, payload) "
                "VALUES (:t, 1, 'task.received', '{}')"
            ),
            {"t": task_id},
        )
    with pytest.raises(DBAPIError, match="duplicate key"):
        async with worker_engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO task_events (task_id, seq, type, payload) "
                    "VALUES (:t, 1, 'task.queued', '{}')"
                ),
                {"t": task_id},
            )


async def _seed_artifact_and_saved(admin_engine: AsyncEngine, owner: uuid.UUID) -> uuid.UUID:
    task_id = await _seed_task(admin_engine, owner)
    async with admin_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO context_artifacts (owner_id, media_type, byte_size, width, height, "
                "bytes) VALUES (:o, 'image/png', 1, 1, 1, '\\x00'::bytea)"
            ),
            {"o": owner},
        )
        await conn.execute(
            text("INSERT INTO saved_receipts (owner_id, task_id) VALUES (:o, :t)"),
            {"o": owner, "t": task_id},
        )
    return task_id


async def test_api_wrong_owner_sees_zero_artifacts_and_saved(
    admin_engine: AsyncEngine, api_engine: AsyncEngine
) -> None:
    await _seed_artifact_and_saved(admin_engine, OWNER_A)
    counts = (
        "SELECT (SELECT count(*) FROM context_artifacts) + (SELECT count(*) FROM saved_receipts)"
    )
    async with owner_transaction(api_engine, OWNER_B) as conn:
        assert (await conn.execute(text(counts))).scalar_one() == 0
    async with owner_transaction(api_engine, OWNER_A) as conn:
        assert (await conn.execute(text(counts))).scalar_one() == 2


async def test_api_can_delete_own_task_and_cascade_removes_saved(
    admin_engine: AsyncEngine, api_engine: AsyncEngine
) -> None:
    task_id = await _seed_artifact_and_saved(admin_engine, OWNER_A)
    async with owner_transaction(api_engine, OWNER_B) as conn:  # not theirs: zero rows touched
        result = await conn.execute(text("DELETE FROM tasks WHERE id = :t"), {"t": task_id})
        assert result.rowcount == 0
    async with owner_transaction(api_engine, OWNER_A) as conn:
        result = await conn.execute(text("DELETE FROM tasks WHERE id = :t"), {"t": task_id})
        assert result.rowcount == 1
    async with admin_engine.connect() as conn:
        saved = await conn.scalar(text("SELECT count(*) FROM saved_receipts"))
        assert saved == 0


async def test_worker_can_delete_artifacts_but_not_read_saved(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    await _seed_artifact_and_saved(admin_engine, OWNER_A)
    async with worker_engine.begin() as conn:
        result = await conn.execute(text("DELETE FROM context_artifacts"))
        assert result.rowcount == 1
        with pytest.raises(ProgrammingError):
            await conn.execute(text("SELECT count(*) FROM saved_receipts"))
