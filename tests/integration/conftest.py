"""Integration tests need a real Postgres 17. Without RELAY_DATABASE_URL they are
skipped locally; the CI `integration` job fails on any skip, so a skip is never
evidence of a pass."""

import os
from pathlib import Path

import pytest

DATABASE_URL = os.environ.get("RELAY_DATABASE_URL")
_HERE = Path(__file__).parent


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if DATABASE_URL:
        return
    skip = pytest.mark.skip(reason="RELAY_DATABASE_URL not set: integration tests need Postgres")
    for item in items:
        if item.path.is_relative_to(_HERE):
            item.add_marker(skip)


def asyncpg_dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


@pytest.fixture(scope="session")
def admin_dsn() -> str:
    assert DATABASE_URL is not None
    return asyncpg_dsn(DATABASE_URL)
