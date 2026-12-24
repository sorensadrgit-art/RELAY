"""Worker-side feature flags: a cached, fail-open-to-last-known source behind the
policy controller (spec M17: per-tool kill switch; browser off without losing fetch)."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from relay_api.domain.flags import DEFAULTS
from relay_api.settings import Settings
from relay_worker.flags import FlagSource
from relay_worker.orchestrator import Deps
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


async def test_search_flag_off_stops_before_any_search() -> None:
    from dataclasses import replace

    from relay_worker.orchestrator import _candidates
    from relay_worker.providers.model import Intent

    class NeverSearch:
        async def candidates(self, objective: str, intent: Intent) -> list[str]:
            raise AssertionError("search must not run when tool.public_search is off")

    source = FlagSource(Reader({"tool.public_search": False}), clock=Clock())
    policy = PolicyController(Settings(environment="test"), flags=source)
    await source.refresh()
    deps = Deps(
        settings=Settings(environment="test"),
        model=None,
        search=NeverSearch(),
        policy=policy,
        url_policy=None,
    )  # type: ignore[arg-type]
    intent = Intent(task_type="FIND", success_predicate=["x"])
    run = _FakeRun(context_url=None)
    assert await _candidates(run, intent, deps) == []
    assert run.stop_code == "POLICY_TOOL_DISABLED"
    with_page = _FakeRun(context_url="https://e.com/page")
    assert await _candidates(with_page, intent, replace(deps)) == ["https://e.com/page"]
    assert with_page.stop_code is None


def _FakeRun(context_url: str | None):  # noqa: N802 - tiny factory
    from relay_worker.orchestrator import _Run

    return _Run(task_id=uuid.uuid4(), objective="o", context_url=context_url, deadline_at=NOW)


async def test_step_refreshes_flags_before_touching_the_database() -> None:
    from relay_worker.orchestrator import _step
    from relay_worker.providers.model import Intent

    class Boom(Exception):
        pass

    class Policy:
        async def refresh_flags(self) -> None:
            raise Boom

    deps = Deps(
        settings=Settings(environment="test"),
        model=None,
        search=None,
        policy=Policy(),
        url_policy=None,
    )  # type: ignore[arg-type]
    with pytest.raises(Boom):
        await _step(
            None,
            None,
            _FakeRun(None),
            Intent(task_type="FIND", success_predicate=["x"]),
            1,
            "https://e.com",
            deps,
            asyncio.Event(),
        )  # type: ignore[arg-type]
