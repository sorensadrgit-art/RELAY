"""Worker-side feature flags: a cached, fail-open-to-last-known source behind the
policy controller (spec M17: per-tool kill switch; browser off without losing fetch)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from relay_api.domain.flags import DEFAULTS
from relay_api.settings import Settings
from relay_worker.flags import FlagSource
from relay_worker.policy import PolicyController, ToolRequest, Usage

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


class Reader:
    def __init__(self, rows: dict[str, bool] | Exception) -> None:
        self.rows, self.calls = rows, 0

    async def __call__(self) -> dict[str, bool]:
        self.calls += 1
        if isinstance(self.rows, Exception):
            raise self.rows
        return {**DEFAULTS, **self.rows}


class Clock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def _req(tool: str) -> ToolRequest:
    return ToolRequest(task_id=uuid.uuid4(), tool=tool, input={"url": "https://e.com"}, step=1)


def _usage() -> Usage:
    return Usage(tool_actions=0, est_cost_cents=0, deadline_at=NOW + timedelta(seconds=60))


def test_defaults_when_never_loaded() -> None:
    assert FlagSource(Reader({}), clock=Clock()).enabled("tool.safe_public_fetch") is True
    assert FlagSource(Reader({}), clock=Clock()).enabled("tool.unknown") is True


async def test_refresh_reads_rows_and_caches_for_ttl() -> None:
    reader, clock = Reader({"tool.safe_public_fetch": False}), Clock()
    src = FlagSource(reader, clock=clock, ttl_s=5.0)
    await src.refresh()
    await src.refresh()
    assert reader.calls == 1
    assert src.enabled("tool.safe_public_fetch") is False
    clock.t += 5.1
    await src.refresh()
    assert reader.calls == 2


async def test_db_error_keeps_last_values() -> None:
    reader, clock = Reader({"tool.safe_public_fetch": False}), Clock()
    src = FlagSource(reader, clock=clock, ttl_s=5.0)
    await src.refresh()
    reader.rows = RuntimeError("connection lost")
    clock.t += 10
    await src.refresh()  # must not raise
    assert reader.calls == 2
    assert src.enabled("tool.safe_public_fetch") is False


async def test_policy_denies_tool_when_flag_off() -> None:
    src = FlagSource(Reader({"tool.safe_public_fetch": False}), clock=Clock())
    await src.refresh()
    policy = PolicyController(Settings(environment="test"), flags=src)
    assert policy.check(_req("safe_public_fetch"), _usage(), NOW).code == "POLICY_TOOL_DISABLED"
    assert policy.check(_req("public_search"), _usage(), NOW).allowed


async def test_env_off_beats_db_on_for_browser() -> None:
    src = FlagSource(Reader({"tool.browser_action": True}), clock=Clock())
    await src.refresh()
    policy = PolicyController(Settings(environment="test", browser_enabled=False), flags=src)
    assert policy.check(_req("browser_action"), _usage(), NOW).code == "POLICY_TOOL_DISABLED"


@pytest.mark.asyncio
async def test_refresh_flags_without_a_source_is_a_noop() -> None:
    await PolicyController(Settings(environment="test")).refresh_flags()
