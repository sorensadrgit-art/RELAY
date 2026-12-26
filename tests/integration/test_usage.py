"""Usage ledger: counts, budget stop, owner-scoped totals, and a schema that can
never hold page text."""

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.main import create_app
from relay_api.settings import Settings
from relay_worker.main import run_once
from tests.conftest import AUDIENCE, ISSUER, DevKeys, MintToken
from tests.integration.slice import make_deps, rows, seed_queued


@pytest_asyncio.fixture
async def client(
    api_url: str, admin_engine: AsyncEngine, dev_keys: DevKeys
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(
        Settings(
            environment="test",
            jwt_issuer=ISSUER,
            jwt_audience=AUDIENCE,
            jwt_dev_public_key_pem=dev_keys.public_pem,
            api_database_url=api_url,
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    await app.state.engine.dispose()


async def test_ledger_counts_tool_actions(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    tid = await seed_queued(admin_engine, context_url="https://fixture.example/")
    assert await run_once(worker_engine, make_deps(), "w1")
    [ledger] = await rows(admin_engine, "SELECT * FROM usage_ledger WHERE task_id = :t", t=tid)
    assert (ledger.tool_actions, ledger.est_cost_cents) == (1, 0)
    assert (ledger.model_input_tokens, ledger.model_output_tokens) == (0, 0)


async def test_budget_exhausted_before_any_fetch_is_blocked_with_code(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    # the "expensive" fixture declares cost_cents = 10, the whole cap, before any fetch
    tid = await seed_queued(
        admin_engine,
        objective="An expensive lookup of a program",
        context_url="https://fixture.example/",
    )
    assert await run_once(worker_engine, make_deps(), "w1")
    [task] = await rows(admin_engine, "SELECT state FROM tasks WHERE id = :t", t=tid)
    assert task.state == "BLOCKED"
    actions = await rows(
        admin_engine, "SELECT state, result FROM tool_actions WHERE task_id = :t", t=tid
    )
    assert [(a.state, a.result["code"]) for a in actions] == [("DENIED", "POLICY_BUDGET")]
    [ledger] = await rows(admin_engine, "SELECT * FROM usage_ledger WHERE task_id = :t", t=tid)
    assert (ledger.tool_actions, ledger.est_cost_cents) == (0, 10)
    [last] = await rows(
        admin_engine,
        "SELECT type, payload FROM task_events WHERE task_id = :t ORDER BY seq DESC LIMIT 1",
        t=tid,
    )
    assert (last.type, last.payload["status"], last.payload["code"]) == (
        "task.blocked",
        "BLOCKED",
        "POLICY_BUDGET",
    )
    [receipt] = await rows(
        admin_engine, "SELECT status, missing FROM receipts WHERE task_id = :t", t=tid
    )
    assert receipt.status == "BLOCKED" and receipt.missing == [
        {"field": "program_name", "value": "Not published"}
    ]


async def test_usage_endpoint_owner_scoped_totals(
    client: httpx.AsyncClient,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    mint_token: MintToken,
) -> None:
    me, other = uuid.uuid4(), uuid.uuid4()
    await seed_queued(admin_engine, me, context_url="https://fixture.example/")
    await seed_queued(admin_engine, me)
    await seed_queued(admin_engine, other, context_url="https://fixture.example/")
    while await run_once(worker_engine, make_deps(), "w1"):
        pass

    r = await client.get("/v1/usage", headers={"Authorization": f"Bearer {mint_token(me)}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tasks_created"] == 2
    assert body["tasks_verified"] == 0  # the fixture page has no fee: PARTIAL, never VERIFIED
    assert body["tool_actions"] == 2
    assert body["est_cost_cents"] == 0
    assert body["limits"] == {
        "active_tasks": 1,
        "tool_actions": 15,
        "cost_cap_cents": 10,
        "daily_tasks": None,
    }
    assert body["period_start"].endswith("T00:00:00Z") and body["period_start"][8:10] == "01"

    r = await client.get("/v1/usage", headers={"Authorization": f"Bearer {mint_token(other)}"})
    assert r.json()["tasks_created"] == 1 and r.json()["tool_actions"] == 1

    r = await client.get(
        "/v1/usage", headers={"Authorization": f"Bearer {mint_token(uuid.uuid4())}"}
    )
    assert r.status_code == 200 and r.json()["tasks_created"] == 0

    assert (await client.get("/v1/usage")).status_code == 401


async def test_ledger_has_no_raw_content_columns(admin_engine: AsyncEngine) -> None:
    cols = await rows(
        admin_engine,
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_name = 'usage_ledger' ORDER BY ordinal_position",
    )
    assert {c.column_name for c in cols} == {
        "task_id",
        "tool_actions",
        "model_input_tokens",
        "model_output_tokens",
        "est_cost_cents",
        "updated_at",
    }
    assert not any(
        c.data_type in ("text", "jsonb", "json", "bytea", "character varying") for c in cols
    )
