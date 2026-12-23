"""GET /v1/tasks/{id} and GET /v1/tasks through RLS as relay_api."""

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.main import create_app
from relay_api.settings import Settings
from tests.conftest import AUDIENCE, ISSUER, DevKeys, MintToken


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
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    await app.state.engine.dispose()


async def _seed(
    admin_engine: AsyncEngine, owner: uuid.UUID, n: int, state: str = "VERIFIED"
) -> list[uuid.UUID]:
    """Seed n tasks with the admin role; pairs share a created_at so the id tiebreak
    in the cursor is exercised."""
    ids: list[uuid.UUID] = []
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner}
        )
        for i in range(n):
            tid = await conn.scalar(
                text(
                    "INSERT INTO tasks (owner_id, state, objective, budget, created_at) "
                    "VALUES (:o, :s, :obj, '{}'::jsonb, now() - make_interval(secs => :age)) "
                    "RETURNING id"
                ),
                {"o": owner, "s": state, "obj": f"task {i}", "age": i // 2},
            )
            assert isinstance(tid, uuid.UUID)
            ids.append(tid)
    return ids


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_other_users_task_is_404_not_403(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    (theirs,) = await _seed(admin_engine, uuid.uuid4(), 1)
    r = await client.get(f"/v1/tasks/{theirs}", headers=_auth(mint_token()))
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"


async def test_own_task_is_readable(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    me = uuid.uuid4()
    (mine,) = await _seed(admin_engine, me, 1)
    r = await client.get(f"/v1/tasks/{mine}", headers=_auth(mint_token(me)))
    assert r.status_code == 200
    assert r.json()["id"] == str(mine)
    assert r.json()["state"] == "VERIFIED"


async def test_list_returns_only_own_tasks(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    me, other = uuid.uuid4(), uuid.uuid4()
    mine = await _seed(admin_engine, me, 3)
    await _seed(admin_engine, other, 3)
    r = await client.get("/v1/tasks", headers=_auth(mint_token(me)))
    assert r.status_code == 200
    body = r.json()
    assert {t["id"] for t in body["items"]} == {str(i) for i in mine}
    assert body["next_cursor"] is None


async def test_cursor_pagination_is_stable_and_complete(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    me = uuid.uuid4()
    seeded = {str(i) for i in await _seed(admin_engine, me, 25)}
    seen: list[str] = []
    cursor: str | None = None
    sizes: list[int] = []
    for _ in range(5):
        params = {"limit": "10"} | ({"cursor": cursor} if cursor else {})
        r = await client.get("/v1/tasks", params=params, headers=_auth(mint_token(me)))
        assert r.status_code == 200, r.text
        body = r.json()
        sizes.append(len(body["items"]))
        seen += [t["id"] for t in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert sizes == [10, 10, 5]
    assert len(seen) == len(set(seen)) == 25
    assert set(seen) == seeded


async def test_state_filter(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    me = uuid.uuid4()
    await _seed(admin_engine, me, 2, state="VERIFIED")
    blocked = await _seed(admin_engine, me, 1, state="BLOCKED")
    r = await client.get("/v1/tasks", params={"state": "BLOCKED"}, headers=_auth(mint_token(me)))
    assert [t["id"] for t in r.json()["items"]] == [str(blocked[0])]
    bad = await client.get("/v1/tasks", params={"state": "NOPE"}, headers=_auth(mint_token(me)))
    assert bad.status_code == 422


async def test_bad_cursor_and_limit_are_422(
    client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    h = _auth(mint_token())
    assert (await client.get("/v1/tasks", params={"cursor": "!!"}, headers=h)).status_code == 422
    assert (await client.get("/v1/tasks", params={"limit": "101"}, headers=h)).status_code == 422
