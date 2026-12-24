"""One-shot for the staging `migrate` service: run migrations as relay_admin, then give the
NOLOGIN app roles their passwords from the environment so api/worker can connect."""

import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from relay_api.migrate import upgrade_to_head


async def main() -> None:
    url = os.environ["RELAY_DATABASE_URL"]
    await upgrade_to_head(url)
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            # relay_admin is the cluster superuser (POSTGRES_USER), so this is allowed; the
            # ALTER ROLE below carries a password and must not reach the server log.
            await conn.execute(text("SET LOCAL log_statement = 'none'"))
            for role, var in (
                ("relay_api", "RELAY_API_DB_PASSWORD"),
                ("relay_worker", "RELAY_WORKER_DB_PASSWORD"),
            ):
                pw = os.environ[var].replace("'", "''")  # DDL takes no bind parameters
                await conn.execute(text(f"ALTER ROLE {role} WITH LOGIN PASSWORD '{pw}'"))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
