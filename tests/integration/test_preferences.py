"""GET/PATCH /v1/preferences: the three accessibility switches (spec §3 Access)."""

import uuid

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.conftest import MintToken

DEFAULTS = {"reduced_motion": False, "high_contrast": False, "large_text": False}


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_new_owner_gets_defaults_and_a_profile_row(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    r = await api_client.get("/v1/preferences", headers=_auth(mint_token(owner)))
    assert r.status_code == 200, r.text
    assert r.json() == DEFAULTS
    async with admin_engine.connect() as conn:
        assert (
            await conn.scalar(
                text("SELECT count(*) FROM profiles WHERE owner_id = :o"), {"o": owner}
            )
        ) == 1


async def test_patch_merges_and_reads_back(
    api_client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    token = mint_token()
    r = await api_client.patch(
        "/v1/preferences", json={"high_contrast": True}, headers=_auth(token)
    )
    assert r.status_code == 200, r.text
    assert r.json() == {**DEFAULTS, "high_contrast": True}
    r = await api_client.patch("/v1/preferences", json={"large_text": True}, headers=_auth(token))
    assert r.json() == {**DEFAULTS, "high_contrast": True, "large_text": True}
    assert (await api_client.get("/v1/preferences", headers=_auth(token))).json() == r.json()


async def test_unknown_field_is_rejected(
    api_client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    r = await api_client.patch(
        "/v1/preferences", json={"theme": "dark"}, headers=_auth(mint_token())
    )
    assert r.status_code == 422
    assert r.json()["code"] == "VALIDATION_ERROR"


async def test_other_owner_is_unaffected(
    api_client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    mine, theirs = mint_token(), mint_token()
    await api_client.patch("/v1/preferences", json={"reduced_motion": True}, headers=_auth(mine))
    assert (await api_client.get("/v1/preferences", headers=_auth(theirs))).json() == DEFAULTS
