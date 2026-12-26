"""Hard stops for provider requests: counted before each request, shared by all workers."""

import asyncio
from dataclasses import replace
from datetime import date
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_worker import main as worker_main
from relay_worker.main import run_once
from relay_worker.providers.gemini import GeminiModelProvider
from relay_worker.providers.tavily import TavilySearchProvider
from relay_worker.quota import ProviderQuota
from tests.integration.slice import make_deps, seed_queued

PLAN = '{"task_type": "FIND", "success_predicate": ["program_name"]}'


def _gemini(engine: AsyncEngine, limit: int, status: int = 200) -> tuple[list[int], Any]:
    sent: list[int] = []

    def reply(request: httpx.Request) -> httpx.Response:
        sent.append(1)
        said = PLAN if b"You plan a read-only" in request.content else '{"claims": []}'
        body = {"candidates": [{"content": {"parts": [{"text": said}]}}]}
        return httpx.Response(status, json=body if status == 200 else {})

    quota = ProviderQuota.gemini(engine, limit)
    return sent, GeminiModelProvider(
        "k", "m", transport=httpx.MockTransport(reply), retry_delays=(0, 0), take=quota.take
    )


async def _blocked(admin_engine: AsyncEngine, task_id: Any) -> tuple[str, dict[str, Any]]:
    async with admin_engine.connect() as conn:
        state = await conn.scalar(text("SELECT state FROM tasks WHERE id = :t"), {"t": task_id})
        payload = await conn.scalar(
            text(
                "SELECT payload FROM task_events WHERE task_id = :t "
                "AND type IN ('task.blocked', 'task.partial') ORDER BY seq DESC LIMIT 1"
            ),
            {"t": task_id},
        )
    return str(state), payload


async def test_requests_at_the_same_moment_cannot_pass_the_limit(
    worker_engine: AsyncEngine,
) -> None:
    quota = ProviderQuota.gemini(worker_engine, 3)
    assert sum(await asyncio.gather(*(quota.take() for _ in range(8)))) == 3


async def test_a_new_period_starts_at_zero_and_providers_are_counted_apart(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    gemini, tavily = (
        ProviderQuota.gemini(worker_engine, 1),
        ProviderQuota.tavily(worker_engine, 1),
    )
    assert [await gemini.take(), await gemini.take(), await tavily.take()] == [True, False, True]
    async with admin_engine.begin() as conn:
        day, month = (
            await conn.execute(
                text(
                    "SELECT (now() AT TIME ZONE 'America/Los_Angeles')::date, "
                    "date_trunc('month', now() AT TIME ZONE 'UTC')::date"
                )
            )
        ).one()
        rows = (await conn.execute(text("SELECT provider, period FROM provider_usage"))).all()
        assert {tuple(r) for r in rows} == {("gemini", day), ("tavily", month)}
        await conn.execute(text("UPDATE provider_usage SET period = period - 40"))
    assert await gemini.take() and await tavily.take()


async def test_every_retry_is_counted_and_the_last_allowed_answer_is_kept(
    worker_engine: AsyncEngine,
) -> None:
    sent, model = _gemini(worker_engine, 2, status=503)
    proposed = await model.propose_intent("x", {}, {})
    assert len(sent) == 2 and "503" in proposed.raw


async def test_a_task_that_meets_the_model_limit_says_so(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(admin_engine)
    sent, model = _gemini(worker_engine, 1)
    await ProviderQuota.gemini(worker_engine, 1).take()
    await run_once(worker_engine, replace(make_deps(), model=model), "w1")
    state, payload = await _blocked(admin_engine, task_id)
    assert (state, payload["code"], sent) == ("BLOCKED", "PROVIDER_LIMIT", [])
    assert "Try again later" in payload["message"]


async def test_the_limit_can_be_reached_while_a_page_is_read(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(admin_engine)
    sent, model = _gemini(worker_engine, 1)
    await run_once(
        worker_engine, replace(make_deps(urls=["https://fixture.example/"]), model=model), "w1"
    )
    state, payload = await _blocked(admin_engine, task_id)
    assert (state, payload["code"], len(sent)) == ("BLOCKED", "PROVIDER_LIMIT", 1)


async def test_a_used_up_search_plan_is_not_an_empty_web(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(admin_engine)

    def never(_: httpx.Request) -> httpx.Response:
        raise AssertionError("asked")

    quota = ProviderQuota.tavily(worker_engine, 1)
    await quota.take()
    search = TavilySearchProvider("k", transport=httpx.MockTransport(never), take=quota.take)
    await run_once(worker_engine, replace(make_deps(), search=search), "w1")
    state, payload = await _blocked(admin_engine, task_id)
    assert (state, payload["code"]) == ("BLOCKED", "PROVIDER_LIMIT")


async def test_the_sweep_removes_old_audit_rows_and_old_counts(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with admin_engine.begin() as conn:
        for days in (89, 91):
            await conn.execute(
                text(
                    "INSERT INTO audit_events (at, actor, action) "
                    "VALUES (now() - make_interval(days => :d), 'a', 'test')"
                ),
                {"d": days},
            )
        for day in (date(2020, 1, 1), date.today()):
            await conn.execute(
                text("INSERT INTO provider_usage VALUES ('gemini', :d, 1)"), {"d": day}
            )
    monkeypatch.setattr(worker_main, "_last_sweep", float("-inf"))
    await run_once(worker_engine, make_deps(), "w1")
    async with admin_engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM audit_events")) == 1
        assert await conn.scalar(text("SELECT count(*) FROM provider_usage")) == 1
