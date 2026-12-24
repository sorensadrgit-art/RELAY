"""tool.safe_public_fetch switched off in feature_flags: the worker blocks the task with
POLICY_TOOL_DISABLED and completes no tool action (spec M17 per-tool kill switch)."""

import dataclasses

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_worker.flags import FlagSource
from relay_worker.main import run_once
from relay_worker.policy import PolicyController

from .test_orchestrator import _all, _events, _one, _seed, deps


async def test_fetch_kill_switch_blocks_task_with_code(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    async with admin_engine.begin() as conn:
        await conn.execute(text("DELETE FROM feature_flags"))
        await conn.execute(
            text(
                "INSERT INTO feature_flags (key, enabled) VALUES ('tool.safe_public_fetch', false)"
            )
        )
    try:
        base = deps()
        d = dataclasses.replace(
            base, policy=PolicyController(base.settings, flags=FlagSource.for_engine(worker_engine))
        )
        tid = await _seed(admin_engine, "https://fixture.example/")
        assert await run_once(worker_engine, d, "w1")
        task = await _one(admin_engine, "SELECT state FROM tasks WHERE id = :t", tid)
        assert task.state == "BLOCKED"
        last = (await _events(admin_engine, tid))[-1]
        assert last.type == "task.blocked"
        assert last.payload["code"] == "POLICY_TOOL_DISABLED"
        assert "switched off" in last.payload["message"]
        states = await _all(admin_engine, "SELECT state FROM tool_actions WHERE task_id = :t", tid)
        assert states and all(r.state == "DENIED" for r in states)
    finally:
        async with admin_engine.begin() as conn:
            await conn.execute(text("DELETE FROM feature_flags"))
