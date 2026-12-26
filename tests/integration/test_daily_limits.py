"""Daily task limits: per person and for everyone together. Both are off until the owner sets a
number. The numbers below are for the tests only."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.db import owner_transaction
from relay_api.main import create_app
from relay_api.settings import Settings
from relay_worker import main as worker_main
from relay_worker.main import run_once
from tests.conftest import AUDIENCE, ISSUER, DevKeys, MintToken
from tests.integration.slice import make_deps

BODY = {"objective": "Find the opening hours of the fixture library"}
Api = Callable[..., Any]


@pytest.fixture
def api(api_url: str, admin_engine: AsyncEngine, dev_keys: DevKeys) -> Api:
    @asynccontextmanager
    async def start(**limits: int) -> AsyncIterator[httpx.AsyncClient]:
        app = create_app(
            Settings(
                environment="test",
                jwt_issuer=ISSUER,
                jwt_audience=AUDIENCE,
                jwt_dev_public_key_pem=dev_keys.public_pem,
                api_database_url=api_url,
                **limits,  # type: ignore[arg-type]
            )
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
        await app.state.engine.dispose()

    return start


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _post(
    c: httpx.AsyncClient, token: str, key: str | None = None, **extra: Any
) -> httpx.Response:
    headers = _auth(token) | {"Idempotency-Key": key or f"key-{uuid.uuid4().hex}"}
    return await c.post("/v1/tasks", json=BODY | extra, headers=headers)


async def _run_one(c: httpx.AsyncClient, token: str) -> str:
    """Start a task and stop it, so that the one-active-task rule is not what refuses the next."""
    r = await _post(c, token)
    assert r.status_code == 202, r.text
    task_id: str = r.json()["id"]
    stop = await c.post(f"/v1/tasks/{task_id}/cancellations", headers=_auth(token))
    assert stop.json()["state"] == "CANCELLED"
    return task_id


async def _counts(admin_engine: AsyncEngine) -> tuple[list[int], list[int]]:
    async with admin_engine.connect() as conn:
        people = await conn.execute(text("SELECT count FROM daily_task_counts ORDER BY count"))
        total = await conn.execute(text("SELECT count FROM daily_task_totals ORDER BY day"))
        return list(people.scalars()), list(total.scalars())


async def test_without_numbers_nothing_is_limited_or_stored(
    api: Api, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    token = mint_token()
    async with api() as c:
        for _ in range(3):
            await _run_one(c, token)
        usage = (await c.get("/v1/usage", headers=_auth(token))).json()
    assert await _counts(admin_engine) == ([], [])
    assert usage["limits"]["daily_tasks"] is None and usage["tasks_today"] == 0


async def test_a_person_is_refused_after_their_number_and_others_are_not(
    api: Api, mint_token: MintToken
) -> None:
    token = mint_token()
    async with api(daily_tasks_per_person=2) as c:
        await _run_one(c, token)
        await _run_one(c, token)
        r = await _post(c, token)
        usage = (await c.get("/v1/usage", headers=_auth(token))).json()
        assert (await _post(c, mint_token())).status_code == 202
    assert r.status_code == 429 and r.json()["code"] == "DAILY_LIMIT_PERSON"
    assert 0 < int(r.headers["retry-after"]) <= 86_400
    assert r.json()["details"] == {"limit": 2}
    assert usage["tasks_today"] == 2 and usage["limits"]["daily_tasks"] == 2


async def test_deleting_does_not_give_the_tasks_back(api: Api, mint_token: MintToken) -> None:
    token = mint_token()
    async with api(daily_tasks_per_person=2) as c:
        task_id = await _run_one(c, token)
        gone = await c.delete(f"/v1/tasks/{task_id}", headers=_auth(token))
        assert gone.status_code == 204
        await _run_one(c, token)
        everything = await c.post("/v1/privacy/deletion-requests", headers=_auth(token))
        assert everything.status_code == 202
        assert (await _post(c, token)).status_code == 429
        export = (await c.post("/v1/privacy/exports", headers=_auth(token))).json()
    assert export["tasks"] == [] and export["tasks_today"] == 2  # what is kept is shown


async def test_the_total_holds_for_everyone_and_a_refusal_counts_for_nobody(
    api: Api, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    async with api(daily_tasks_per_person=5, daily_tasks_total=2) as c:
        await _run_one(c, mint_token())
        await _run_one(c, mint_token())
        r = await _post(c, mint_token())
    assert r.status_code == 429 and r.json()["code"] == "DAILY_LIMIT_TOTAL"
    assert int(r.headers["retry-after"]) > 0
    assert "limit" not in r.json()["details"]  # how much others use is not theirs to know
    assert await _counts(admin_engine) == ([1, 1], [2])


async def test_requests_at_the_same_moment_do_not_pass_the_total(
    api: Api, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    async with api(daily_tasks_total=3) as c:
        got = await asyncio.gather(*(_post(c, mint_token()) for _ in range(9)))
    assert sorted(r.status_code for r in got) == [202] * 3 + [429] * 6
    assert await _counts(admin_engine) == ([], [3])  # no number per person: no row per person


async def test_only_a_new_task_counts(
    api: Api, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    token = mint_token()
    async with api(daily_tasks_per_person=1, daily_tasks_total=9) as c:
        bad = await _post(c, token, context_artifact_ids=[str(uuid.uuid4())])
        assert bad.status_code == 422
        first = await _post(c, token, key="same-key-1")
        again = await _post(c, token, key="same-key-1")  # sent again after a lost answer
        assert (first.status_code, again.status_code) == (202, 202)
        assert first.json()["id"] == again.json()["id"]
        assert (await _post(c, token)).json()["code"] == "ACTIVE_TASK_LIMIT"
    assert await _counts(admin_engine) == ([1], [1])


async def test_the_next_day_starts_at_zero_and_old_counts_are_removed(
    api: Api,
    mint_token: MintToken,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = mint_token()
    async with api(daily_tasks_per_person=1, daily_tasks_total=1) as c:
        await _run_one(c, token)
        assert (await _post(c, token)).status_code == 429
        async with admin_engine.begin() as conn:
            for table in ("daily_task_counts", "daily_task_totals"):
                await conn.execute(text(f"UPDATE {table} SET day = day - 1"))  # noqa: S608
        await _run_one(c, token)
    assert await _counts(admin_engine) == ([1, 1], [1, 1])
    monkeypatch.setattr(worker_main, "_last_sweep", float("-inf"))
    await run_once(worker_engine, make_deps(), "w1")
    assert await _counts(admin_engine) == ([1], [1])  # today's stays


async def test_nobody_reads_or_changes_someone_elses_count(
    api: Api, mint_token: MintToken, api_engine: AsyncEngine
) -> None:
    me, other = uuid.uuid4(), uuid.uuid4()
    async with api(daily_tasks_per_person=5) as c:
        await _run_one(c, mint_token(me))
    async with owner_transaction(api_engine, other) as conn:
        assert await conn.scalar(text("SELECT count(*) FROM daily_task_counts")) == 0
        changed = await conn.execute(text("UPDATE daily_task_counts SET count = 0"))
        assert changed.rowcount == 0
