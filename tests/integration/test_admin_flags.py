"""/v1/admin/flags (M17): admin-only reads and writes, and the task-intake kill switch."""

import uuid

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.domain.flags import DEFAULTS
from tests.conftest import MintToken


def _auth(token: str, key: bool = False) -> dict[str, str]:
    h = {"Authorization": f"Bearer {token}"}
    if key:
        h["Idempotency-Key"] = str(uuid.uuid4())
    return h


async def _reset(admin_engine: AsyncEngine) -> None:
    async with admin_engine.begin() as conn:
        await conn.execute(text("DELETE FROM feature_flags"))


async def test_user_role_gets_403_and_no_audit_row(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    await _reset(admin_engine)
    token = mint_token()
    r = await api_client.get("/v1/admin/flags", headers=_auth(token))
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN", r.text
    r = await api_client.put(
        "/v1/admin/flags/tasks.accept", json={"enabled": False}, headers=_auth(token)
    )
    assert r.status_code == 403, r.text
    async with admin_engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM feature_flags")) == 0
        assert (
            await conn.scalar(text("SELECT count(*) FROM audit_events WHERE action = 'set_flag'"))
            == 0
        )


async def test_admin_reads_defaults(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    await _reset(admin_engine)
    r = await api_client.get("/v1/admin/flags", headers=_auth(mint_token(role="admin")))
    assert r.status_code == 200, r.text
    assert r.json() == {"flags": DEFAULTS}


async def test_admin_flips_flag_and_reads_back(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    await _reset(admin_engine)
    admin = mint_token(role="admin")
    r = await api_client.put(
        "/v1/admin/flags/tool.browser_action", json={"enabled": False}, headers=_auth(admin)
    )
    assert r.status_code == 200, r.text
    assert r.json()["flags"]["tool.browser_action"] is False
    r = await api_client.get("/v1/admin/flags", headers=_auth(admin))
    assert r.json()["flags"]["tool.browser_action"] is False
    await _reset(admin_engine)


async def test_unknown_key_404(api_client: httpx.AsyncClient, mint_token: MintToken) -> None:
    r = await api_client.put(
        "/v1/admin/flags/tool.ocr", json={"enabled": False}, headers=_auth(mint_token(role="admin"))
    )
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", r.text


async def test_paused_intake_returns_503_but_reads_work(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    await _reset(admin_engine)
    user, admin = mint_token(), mint_token(role="admin")
    body = {"objective": "Find the opening hours of the fixture library"}
    created = await api_client.post("/v1/tasks", json=body, headers=_auth(user, key=True))
    assert created.status_code == 202, created.text
    tid = created.json()["id"]
    try:
        r = await api_client.put(
            "/v1/admin/flags/tasks.accept", json={"enabled": False}, headers=_auth(admin)
        )
        assert r.status_code == 200, r.text
        r = await api_client.post("/v1/tasks", json=body, headers=_auth(mint_token(), key=True))
        assert r.status_code == 503 and r.json()["code"] == "SERVICE_PAUSED", r.text
        r = await api_client.get(f"/v1/tasks/{tid}", headers=_auth(user))
        assert r.status_code == 200, r.text
    finally:
        await _reset(admin_engine)
