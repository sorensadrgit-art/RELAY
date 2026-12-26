from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.migrate import downgrade_to_base, upgrade_to_head

EXPECTED_TABLES = {
    "profiles",
    "tasks",
    "task_events",
    "idempotency_records",
    "jobs",
    "tool_actions",
    "evidence",
    "receipts",
    "usage_ledger",
    "audit_events",
    "feature_flags",
    "context_artifacts",
    "saved_receipts",
    "daily_task_counts",
    "daily_task_totals",
    "provider_usage",
}


async def _tables(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        )
        return {r[0] for r in rows}


async def test_upgrade_head_then_downgrade_base_roundtrip(
    admin_engine: AsyncEngine, admin_url: str
) -> None:
    assert EXPECTED_TABLES <= await _tables(admin_engine)
    await downgrade_to_base(admin_url)
    assert (await _tables(admin_engine)) & EXPECTED_TABLES == set()
    await upgrade_to_head(admin_url)
    assert EXPECTED_TABLES <= await _tables(admin_engine)


async def test_rls_enabled_on_every_owner_table(admin_engine: AsyncEngine) -> None:
    async with admin_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT relname FROM pg_class "
                "WHERE relrowsecurity AND relnamespace = 'public'::regnamespace"
            )
        )
        rls = {r[0] for r in rows}
    assert {
        "profiles",
        "tasks",
        "task_events",
        "idempotency_records",
        "jobs",
        "tool_actions",
        "evidence",
        "receipts",
        "usage_ledger",
        "context_artifacts",
        "saved_receipts",
        "daily_task_counts",
    } <= rls


async def test_profiles_have_a_preferences_column(admin_engine: AsyncEngine) -> None:
    async with admin_engine.connect() as conn:
        default = await conn.scalar(
            text(
                "SELECT column_default FROM information_schema.columns "
                "WHERE table_name = 'profiles' AND column_name = 'preferences'"
            )
        )
    assert default is not None and "jsonb" in str(default)


async def test_app_roles_are_unprivileged(admin_engine: AsyncEngine) -> None:
    async with admin_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb "
                "FROM pg_roles WHERE rolname IN ('relay_api', 'relay_worker')"
            )
        )
        roles = {r[0]: r[1:] for r in rows}
    assert set(roles) == {"relay_api", "relay_worker"}
    for flags in roles.values():
        assert flags == (False, False, False, False)
