import asyncpg


async def test_postgres_17_reachable(admin_dsn: str) -> None:
    conn = await asyncpg.connect(admin_dsn)
    try:
        version = await conn.fetchval("SELECT version()")
    finally:
        await conn.close()
    assert version.startswith("PostgreSQL 17")
