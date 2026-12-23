"""POST /v1/tasks against the real database as the relay_api role."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.main import create_app
from relay_api.settings import Settings
from tests.conftest import AUDIENCE, ISSUER, DevKeys, MintToken

BODY = {"objective": "Find the opening hours of the fixture library"}


@pytest_asyncio.fixture
async def client(
    api_url: str, admin_engine: AsyncEngine, dev_keys: DevKeys
) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        environment="test",
        jwt_issuer=ISSUER,
        jwt_audience=AUDIENCE,
        jwt_dev_public_key_pem=dev_keys.public_pem,
        api_database_url=api_url,
    )
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await app.state.engine.dispose()


def _headers(token: str, key: str | None = "") -> dict[str, str]:
    """key="" (default) mints a fresh key per call; key=None omits the header."""
    h = {"Authorization": f"Bearer {token}"}
    if key == "":
        key = "key-" + uuid.uuid4().hex
    if key is not None:
        h["Idempotency-Key"] = key
    return h


async def _events(admin_engine: AsyncEngine, task_id: str) -> list[tuple[int, str]]:
    async with admin_engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT seq, type FROM task_events WHERE task_id = :t ORDER BY seq"),
            {"t": task_id},
        )
        return [(r.seq, r.type) for r in rows]


async def test_post_task_202_and_two_events(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    r = await client.post("/v1/tasks", json=BODY, headers=_headers(mint_token()))
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["state"] == "QUEUED"
    assert body["revision"] == 1
    assert await _events(admin_engine, body["id"]) == [(1, "task.received"), (2, "task.queued")]
    async with admin_engine.connect() as conn:
        jobs = (
            await conn.execute(text("SELECT state FROM jobs WHERE task_id = :t"), {"t": body["id"]})
        ).all()
    assert [j.state for j in jobs] == ["queued"]


async def test_same_key_same_payload_returns_same_task(
    client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    token = mint_token()
    h = _headers(token, "same-key-0001")
    first = await client.post("/v1/tasks", json=BODY, headers=h)
    second = await client.post("/v1/tasks", json=BODY, headers=h)
    assert (first.status_code, second.status_code) == (202, 202)
    assert first.json()["id"] == second.json()["id"]


async def test_same_key_different_payload_422_mismatch(
    client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    h = _headers(mint_token(), "same-key-0002")
    assert (await client.post("/v1/tasks", json=BODY, headers=h)).status_code == 202
    r = await client.post("/v1/tasks", json={"objective": "something else"}, headers=h)
    assert r.status_code == 422
    assert r.json()["code"] == "IDEMPOTENCY_PAYLOAD_MISMATCH"


async def test_concurrent_same_key_creates_one_task(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    sub = uuid.uuid4()
    h = _headers(mint_token(sub), "race-key-0001")
    responses = await asyncio.gather(
        *(client.post("/v1/tasks", json=BODY, headers=h) for _ in range(10))
    )
    assert {r.status_code for r in responses} == {202}, [r.text for r in responses]
    assert len({r.json()["id"] for r in responses}) == 1
    async with admin_engine.connect() as conn:
        n = await conn.scalar(text("SELECT count(*) FROM tasks WHERE owner_id = :o"), {"o": sub})
    assert n == 1


async def test_second_active_task_409_active_task_limit(
    client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    token = mint_token()
    assert (await client.post("/v1/tasks", json=BODY, headers=_headers(token))).status_code == 202
    r = await client.post("/v1/tasks", json=BODY, headers=_headers(token))
    assert r.status_code == 409
    assert r.json()["code"] == "ACTIVE_TASK_LIMIT"


async def test_owner_cannot_be_set_from_body_422(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    other = uuid.uuid4()
    r = await client.post(
        "/v1/tasks", json={**BODY, "owner_id": str(other)}, headers=_headers(mint_token())
    )
    assert r.status_code == 422
    assert r.json()["code"] == "VALIDATION_ERROR"
    async with admin_engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM tasks")) == 0


async def test_task_owner_is_token_sub(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    sub = uuid.uuid4()
    r = await client.post("/v1/tasks", json=BODY, headers=_headers(mint_token(sub)))
    assert r.status_code == 202
    async with admin_engine.connect() as conn:
        owner = await conn.scalar(
            text("SELECT owner_id FROM tasks WHERE id = :t"), {"t": r.json()["id"]}
        )
    assert owner == sub


async def test_missing_idempotency_key_422(
    client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    r = await client.post("/v1/tasks", json=BODY, headers=_headers(mint_token(), key=None))
    assert r.status_code == 422
    assert r.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
