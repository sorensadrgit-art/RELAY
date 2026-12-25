"""GET /v1/tasks/{id}/events: JSON pages and SSE with Last-Event-ID resume.

SSE tests are synchronous and finite: the test clients buffer a response until the
app finishes it, so every stream here ends on a terminal event.
"""

import asyncio
import json
import threading
import time
import uuid
from collections.abc import AsyncIterator, Iterable

import httpx
import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from relay_api.domain import events as events_mod
from relay_api.main import create_app
from relay_api.settings import Settings
from tests.conftest import AUDIENCE, ISSUER, DevKeys, MintToken


def _settings(api_url: str, dev_keys: DevKeys) -> Settings:
    return Settings(
        environment="test",
        jwt_issuer=ISSUER,
        jwt_audience=AUDIENCE,
        jwt_dev_public_key_pem=dev_keys.public_pem,
        api_database_url=api_url,
    )


@pytest_asyncio.fixture
async def client(
    api_url: str, admin_engine: AsyncEngine, dev_keys: DevKeys
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(_settings(api_url, dev_keys))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    await app.state.engine.dispose()


async def _seed(admin_engine: AsyncEngine, owner: uuid.UUID, events: list[str]) -> uuid.UUID:
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner}
        )
        tid = await conn.scalar(
            text(
                "INSERT INTO tasks (owner_id, state, objective, budget) "
                "VALUES (:o, 'QUEUED', 'x', '{}'::jsonb) RETURNING id"
            ),
            {"o": owner},
        )
        assert isinstance(tid, uuid.UUID)
        for i, t in enumerate(events, start=1):
            await conn.execute(
                text(
                    "INSERT INTO task_events (task_id, seq, type, payload) "
                    "VALUES (:t, :s, :ty, CAST(:p AS jsonb))"
                ),
                {"t": tid, "s": i, "ty": t, "p": json.dumps({"i": i})},
            )
    return tid


def _auth(token: str, **extra: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **extra}


async def test_events_are_gapless_and_ordered(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me, ["task.received", "task.queued", "task.running"])
    r = await client.get(f"/v1/tasks/{tid}/events", headers=_auth(mint_token(me)))
    assert r.status_code == 200, r.text
    body = r.json()
    assert [e["seq"] for e in body["items"]] == [1, 2, 3]
    assert [e["type"] for e in body["items"]] == ["task.received", "task.queued", "task.running"]
    assert body["items"][0]["payload"] == {"i": 1}
    assert body["next_after"] == 3


async def test_after_param_excludes_seen(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    me = uuid.uuid4()
    tid = await _seed(admin_engine, me, ["task.received", "task.queued", "task.running"])
    r = await client.get(
        f"/v1/tasks/{tid}/events", params={"after": 2}, headers=_auth(mint_token(me))
    )
    assert [e["seq"] for e in r.json()["items"]] == [3]
    empty = await client.get(
        f"/v1/tasks/{tid}/events", params={"after": 3}, headers=_auth(mint_token(me))
    )
    assert empty.json() == {"items": [], "next_after": 3}


async def test_other_owner_404(
    client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    tid = await _seed(admin_engine, uuid.uuid4(), ["task.received"])
    r = await client.get(f"/v1/tasks/{tid}/events", headers=_auth(mint_token()))
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"
    sse = await client.get(
        f"/v1/tasks/{tid}/events", headers=_auth(mint_token(), Accept="text/event-stream")
    )
    assert sse.status_code == 404


# ---- SSE (sync, finite) -------------------------------------------------------


def _run(coro):  # type: ignore[no-untyped-def]
    return asyncio.run(coro)


def _parse_sse(lines: Iterable[str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for line in lines:
        if line == "":
            if cur:
                out.append(cur)
                cur = {}
        elif line.startswith(":"):
            out.append({"comment": line})
        else:
            k, _, v = line.partition(": ")
            cur[k] = v
    return out


@pytest.fixture
def sse_app(api_url: str, admin_url: str, dev_keys: DevKeys):  # type: ignore[no-untyped-def]
    async def reset() -> None:
        eng = create_async_engine(admin_url, poolclass=NullPool)
        async with eng.begin() as conn:
            await conn.execute(text("TRUNCATE tasks, profiles CASCADE"))
        await eng.dispose()

    _run(reset())
    return create_app(_settings(api_url, dev_keys))


def test_sse_resumes_from_last_event_id(sse_app, admin_url: str, mint_token: MintToken) -> None:  # type: ignore[no-untyped-def]
    me = uuid.uuid4()
    eng = create_async_engine(admin_url, poolclass=NullPool)
    tid = _run(_seed(eng, me, ["task.received", "task.queued", "task.verified"]))
    with TestClient(sse_app) as client:
        first = client.get(
            f"/v1/tasks/{tid}/events", headers=_auth(mint_token(me), Accept="text/event-stream")
        )
        assert first.status_code == 200
        assert first.headers["content-type"].startswith("text/event-stream")
        events = [e for e in _parse_sse(first.text.splitlines()) if "id" in e]
        assert [e["id"] for e in events] == ["1", "2", "3"]
        assert events[2]["event"] == "task.verified"
        assert json.loads(events[2]["data"])["seq"] == 3

        resumed = client.get(
            f"/v1/tasks/{tid}/events",
            headers=_auth(mint_token(me), **{"Accept": "text/event-stream", "Last-Event-ID": "2"}),
        )
        events = [e for e in _parse_sse(resumed.text.splitlines()) if "id" in e]
        assert [e["id"] for e in events] == ["3"]
    _run(eng.dispose())


def test_sse_closes_after_terminal_event_and_keeps_alive(  # type: ignore[no-untyped-def]
    sse_app, admin_url: str, mint_token: MintToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stream a live task; a background writer finishes it after ~1 s. The stream
    must carry a keepalive comment while waiting, then the terminal event, then end."""
    monkeypatch.setattr(events_mod, "KEEPALIVE_S", 0.2)
    me = uuid.uuid4()
    eng = create_async_engine(admin_url, poolclass=NullPool)
    tid = _run(_seed(eng, me, ["task.received", "task.queued"]))

    async def finish() -> None:
        async with eng.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO task_events (task_id, seq, type, payload) "
                    "VALUES (:t, 3, 'task.blocked', '{}'::jsonb)"
                ),
                {"t": tid},
            )
            await conn.execute(text("UPDATE tasks SET state = 'BLOCKED' WHERE id = :t"), {"t": tid})

    def writer() -> None:
        time.sleep(1.0)
        _run(finish())

    t = threading.Thread(target=writer)
    started = time.monotonic()
    t.start()
    with TestClient(sse_app) as client:
        r = client.get(
            f"/v1/tasks/{tid}/events", headers=_auth(mint_token(me), Accept="text/event-stream")
        )
    t.join()
    elapsed = time.monotonic() - started
    assert r.status_code == 200
    parsed = _parse_sse(r.text.splitlines())
    assert [e["id"] for e in parsed if "id" in e] == ["1", "2", "3"]
    assert any(e.get("comment") == ": keepalive" for e in parsed)
    assert elapsed < 5, elapsed
    _run(eng.dispose())


def test_a_stream_resumed_after_the_last_event_ends(  # type: ignore[no-untyped-def]
    sse_app, admin_url: str, mint_token: MintToken
) -> None:
    me = uuid.uuid4()
    eng = create_async_engine(admin_url, poolclass=NullPool)
    tid = _run(_seed(eng, me, ["task.received", "task.queued", "task.blocked"]))

    async def end() -> None:
        async with eng.begin() as conn:
            await conn.execute(text("UPDATE tasks SET state = 'BLOCKED' WHERE id = :t"), {"t": tid})

    async def read() -> list[str]:
        engine = sse_app.state.engine
        try:
            async with asyncio.timeout(3):
                return [e async for e in events_mod.event_stream(engine, me, tid, 3)]
        finally:
            await engine.dispose()

    _run(end())
    assert _run(read()) == []
    _run(eng.dispose())


def test_an_event_number_too_large_for_the_database_is_a_422(  # type: ignore[no-untyped-def]
    sse_app, mint_token: MintToken
) -> None:
    url = f"/v1/tasks/{uuid.uuid4()}/events"
    with TestClient(sse_app) as client:
        auth = _auth(mint_token(uuid.uuid4()))
        assert client.get(url, params={"after": 2**31}, headers=auth).status_code == 422
        late = auth | {"Last-Event-ID": str(2**31)}
        assert client.get(url, headers=late).status_code == 422
