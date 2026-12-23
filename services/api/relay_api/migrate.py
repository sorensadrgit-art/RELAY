"""Programmatic migrations (async, connection-sharing). Usage:
python -m relay_api.migrate upgrade|downgrade   (reads RELAY_DATABASE_URL, the admin URL)
"""

import asyncio
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

_INI = Path(__file__).parent / "migrations" / "alembic.ini"


def _run(connection: Connection, action: str, revision: str) -> None:
    cfg = Config(str(_INI))
    cfg.attributes["connection"] = connection
    getattr(command, action)(cfg, revision)


async def _migrate(url: str, action: str, revision: str) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(_run, action, revision)
    finally:
        await engine.dispose()


async def upgrade_to_head(url: str) -> None:
    await _migrate(url, "upgrade", "head")


async def downgrade_to_base(url: str) -> None:
    await _migrate(url, "downgrade", "base")


def main(argv: list[str]) -> int:
    from relay_api.settings import Settings

    url = Settings().database_url
    match argv:
        case ["upgrade"]:
            asyncio.run(upgrade_to_head(url))
        case ["downgrade"]:
            asyncio.run(downgrade_to_base(url))
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
