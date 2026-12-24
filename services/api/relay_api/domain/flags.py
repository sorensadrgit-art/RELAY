"""Feature flags and per-tool kill switches (spec M17, audit G-9). Rows are global:
no owner, no RLS. A missing row means the default (on). Writes come only from the
admin router and leave an audit_events row."""

import json
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

KNOWN_FLAGS: frozenset[str] = frozenset(
    {"tasks.accept", "tool.public_search", "tool.safe_public_fetch", "tool.browser_action"}
)
DEFAULTS: dict[str, bool] = dict.fromkeys(sorted(KNOWN_FLAGS), True)


async def read_flags(conn: AsyncConnection) -> dict[str, bool]:
    rows = (await conn.execute(text("SELECT key, enabled FROM feature_flags"))).all()
    return {**DEFAULTS, **{r.key: r.enabled for r in rows if r.key in KNOWN_FLAGS}}


async def set_flag(conn: AsyncConnection, key: str, enabled: bool, actor: UUID) -> dict[str, bool]:
    if key not in KNOWN_FLAGS:
        raise ValueError(f"unknown flag: {key}")
    await conn.execute(
        text(
            "INSERT INTO feature_flags (key, enabled, updated_at, updated_by) "
            "VALUES (:k, :e, now(), :a) ON CONFLICT (key) DO UPDATE "
            "SET enabled = EXCLUDED.enabled, updated_at = now(), updated_by = EXCLUDED.updated_by"
        ),
        {"k": key, "e": enabled, "a": actor},
    )
    await conn.execute(
        text(
            "INSERT INTO audit_events (actor, action, target, meta) "
            "VALUES (:a, 'set_flag', :k, CAST(:m AS jsonb))"
        ),
        {"a": str(actor), "k": key, "m": json.dumps({"enabled": enabled})},
    )
    return await read_flags(conn)
