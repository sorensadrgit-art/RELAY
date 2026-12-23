"""Migration 0003: context_artifacts gets an index on task_id (Plan 2 deferred minor)."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def test_context_artifacts_have_a_task_id_index(admin_engine: AsyncEngine) -> None:
    async with admin_engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT indexname FROM pg_indexes WHERE tablename = 'context_artifacts'")
        )
        assert "context_artifacts_task_id_idx" in {r[0] for r in rows}
