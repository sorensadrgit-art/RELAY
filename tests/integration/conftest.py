"""Integration tests need a real Postgres 17. Without RELAY_DATABASE_URL they are
skipped locally; the CI `integration` job fails on any skip, so a skip is never
evidence of a pass.

RELAY_DATABASE_URL is the admin (migration) connection. The app roles
`relay_api` and `relay_worker` are created NOLOGIN by migration 0001; this
conftest grants them LOGIN with test passwords, the same way a deployment would.
"""

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from relay_api.migrate import upgrade_to_head
from tests.conftest import DevKeys

DATABASE_URL = os.environ.get("RELAY_DATABASE_URL")
_HERE = Path(__file__).parent
API_PASSWORD = "relay_api_test"
WORKER_PASSWORD = "relay_worker_test"

APP_TABLES = (
    "daily_task_counts",
    "daily_task_totals",
    "provider_usage",
    "saved_receipts",
    "context_artifacts",
    "usage_ledger",
    "receipts",
    "evidence",
    "tool_actions",
    "jobs",
    "idempotency_records",
    "task_events",
    "tasks",
    "profiles",
    "audit_events",
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if DATABASE_URL:
        return
    skip = pytest.mark.skip(reason="RELAY_DATABASE_URL not set: integration tests need Postgres")
    for item in items:
        if item.path.is_relative_to(_HERE):
            item.add_marker(skip)


def asyncpg_dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def role_url(admin_url: str, role: str, password: str) -> str:
    return make_url(admin_url).set(username=role, password=password).render_as_string(False)


@pytest.fixture(scope="session")
def admin_url() -> str:
    assert DATABASE_URL is not None
    return DATABASE_URL


@pytest.fixture(scope="session")
def admin_dsn(admin_url: str) -> str:
    return asyncpg_dsn(admin_url)


async def _prepare_schema(admin_url: str) -> None:
    await upgrade_to_head(admin_url)
    engine = create_async_engine(admin_url, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(text(f"ALTER ROLE relay_api WITH LOGIN PASSWORD '{API_PASSWORD}'"))
        await conn.execute(text(f"ALTER ROLE relay_worker WITH LOGIN PASSWORD '{WORKER_PASSWORD}'"))
    await engine.dispose()


@pytest.fixture(scope="session")
def schema(admin_url: str) -> None:
    asyncio.run(_prepare_schema(admin_url))


@pytest.fixture(scope="session")
def api_url(admin_url: str, schema: None) -> str:
    return role_url(admin_url, "relay_api", API_PASSWORD)


@pytest.fixture(scope="session")
def worker_url(admin_url: str, schema: None) -> str:
    return role_url(admin_url, "relay_worker", WORKER_PASSWORD)


async def _engine(url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def admin_engine(admin_url: str, schema: None) -> AsyncIterator[AsyncEngine]:
    async for e in _engine(admin_url):
        async with e.begin() as conn:
            await conn.execute(text(f"TRUNCATE {', '.join(APP_TABLES)} CASCADE"))
        yield e


@pytest_asyncio.fixture
async def api_engine(api_url: str, admin_engine: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    async for e in _engine(api_url):
        yield e


@pytest_asyncio.fixture
async def worker_engine(worker_url: str, admin_engine: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    async for e in _engine(worker_url):
        yield e


@pytest_asyncio.fixture
async def api_client(
    api_url: str, admin_engine: AsyncEngine, dev_keys: DevKeys
) -> AsyncIterator[httpx.AsyncClient]:
    """The API as the relay_api role, in-process, for route tests."""
    from relay_api.main import create_app
    from relay_api.settings import Settings
    from tests.conftest import AUDIENCE, ISSUER

    app = create_app(
        Settings(
            environment="test",
            jwt_issuer=ISSUER,
            jwt_audience=AUDIENCE,
            jwt_dev_public_key_pem=dev_keys.public_pem,
            api_database_url=api_url,
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    await app.state.engine.dispose()
