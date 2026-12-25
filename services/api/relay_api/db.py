"""Database access. The API connects as the `relay_api` role (RLS enforced) and
scopes every transaction to one owner via a transaction-local, parametrized
set_config. The worker connects as `relay_worker`. Neither role can bypass RLS."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine


def make_engine(url: str) -> AsyncEngine:
    return create_async_engine(url, pool_pre_ping=True)


@asynccontextmanager
async def owner_transaction(
    engine: AsyncEngine, owner_id: UUID, *, snapshot: bool = False
) -> AsyncIterator[AsyncConnection]:
    """One transaction whose RLS owner is `owner_id` (from the verified JWT only).
    The setting is transaction-local, so a pooled connection never carries it over.
    snapshot: every query sees the data as of the first one."""
    if snapshot:
        engine = engine.execution_options(isolation_level="REPEATABLE READ")
    async with engine.begin() as conn:
        await conn.execute(
            text("SELECT set_config('app.owner_id', :owner, true)"), {"owner": str(owner_id)}
        )
        yield conn
