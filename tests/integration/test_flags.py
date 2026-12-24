"""feature_flags storage (M17, audit G-9): defaults, writes with audit, role grants."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.domain.flags import DEFAULTS, read_flags, set_flag


async def _reset(admin_engine: AsyncEngine) -> None:
    async with admin_engine.begin() as conn:
        await conn.execute(text("DELETE FROM feature_flags"))


async def test_flags_default_true_without_rows(admin_engine: AsyncEngine) -> None:
    await _reset(admin_engine)
    async with admin_engine.connect() as conn:
        assert await read_flags(conn) == DEFAULTS


async def test_set_flag_writes_row_and_audit(
    admin_engine: AsyncEngine, api_engine: AsyncEngine
) -> None:
    await _reset(admin_engine)
    actor = uuid.uuid4()
    async with api_engine.begin() as conn:
        flags = await set_flag(conn, "tool.browser_action", False, actor)
    assert flags["tool.browser_action"] is False and flags["tasks.accept"] is True
    async with admin_engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT enabled, updated_by FROM feature_flags "
                    "WHERE key = 'tool.browser_action'"
                )
            )
        ).one()
        assert (row.enabled, row.updated_by) == (False, actor)
        audit = (
            await conn.execute(
                text(
                    "SELECT actor, action, target, meta FROM audit_events "
                    "WHERE action = 'set_flag' ORDER BY id DESC LIMIT 1"
                )
            )
        ).one()
        assert (audit.actor, audit.target, audit.meta) == (
            str(actor),
            "tool.browser_action",
            {"enabled": False},
        )
    await _reset(admin_engine)


async def test_worker_role_can_read_but_not_write(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    await _reset(admin_engine)
    async with worker_engine.connect() as conn:
        assert (await read_flags(conn))["tool.safe_public_fetch"] is True
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with worker_engine.begin() as conn:
            await set_flag(conn, "tool.safe_public_fetch", False, uuid.uuid4())
