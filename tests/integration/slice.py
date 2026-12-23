"""Shared helpers for FIND-slice integration tests: a queued task, a mock
transport serving the fixture page, stub DNS and a Deps builder."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.settings import Settings
from relay_worker.orchestrator import Deps
from relay_worker.policy import PolicyController, UrlPolicy
from relay_worker.providers.model import Intent, MockModelProvider
from relay_worker.providers.search import FixtureSearchProvider

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
HTML = (FIXTURES / "web" / "summer_soccer" / "index.html").read_bytes()
PUBLIC = "93.184.216.34"
OBJECTIVE = "Find the summer soccer program for my 8 year old in Philadelphia"


async def resolver(host: str) -> list[str]:
    return [PUBLIC]


def fixture_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=HTML)


class ListSearch:
    def __init__(self, urls: list[str]) -> None:
        self.urls = urls

    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        return self.urls


def make_deps(
    *,
    urls: list[str] | None = None,
    clock: Callable[[], datetime] | None = None,
    handler: Callable[[httpx.Request], httpx.Response] = fixture_handler,
    settings: Settings | None = None,
) -> Deps:
    settings = settings or Settings(environment="test")
    return Deps(
        settings=settings,
        model=MockModelProvider(FIXTURES / "model"),
        search=ListSearch(urls)
        if urls is not None
        else FixtureSearchProvider(FIXTURES / "search" / "find.json"),
        policy=PolicyController(settings),
        url_policy=UrlPolicy(resolver=resolver),
        clock=clock or (lambda: datetime.now(UTC)),
        transport=httpx.MockTransport(handler),
    )


async def seed_queued(
    admin_engine: AsyncEngine,
    owner: uuid.UUID | None = None,
    *,
    objective: str = OBJECTIVE,
    context_url: str | None = None,
) -> uuid.UUID:
    owner = owner or uuid.uuid4()
    payload: dict[str, Any] = {
        "objective": objective,
        "context_url": context_url,
        "context_artifact_ids": [],
    }
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner}
        )
        tid = await conn.scalar(
            text(
                "INSERT INTO tasks (owner_id, state, objective, budget, revision) "
                "VALUES (:o, 'QUEUED', :obj, '{}'::jsonb, 1) RETURNING id"
            ),
            {"o": owner, "obj": objective},
        )
        assert isinstance(tid, uuid.UUID)
        for seq, ty, p in ((1, "task.received", payload), (2, "task.queued", {})):
            await conn.execute(
                text(
                    "INSERT INTO task_events (task_id, seq, type, payload) "
                    "VALUES (:t, :s, :ty, CAST(:p AS jsonb))"
                ),
                {"t": tid, "s": seq, "ty": ty, "p": json.dumps(p)},
            )
        await conn.execute(
            text("INSERT INTO jobs (task_id, state) VALUES (:t, 'queued')"), {"t": tid}
        )
    return tid


async def rows(admin_engine: AsyncEngine, sql: str, **params: Any) -> list[Any]:
    async with admin_engine.connect() as conn:
        return list((await conn.execute(text(sql), params)).all())
