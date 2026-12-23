"""The web client runs on another origin; only configured origins may call the API."""

import httpx
import pytest

from relay_api.main import create_app
from relay_api.settings import Settings

PREFLIGHT = {
    "Origin": "http://localhost:3000",
    "Access-Control-Request-Method": "POST",
    "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
}


async def _preflight(origin: str) -> httpx.Response:
    app = create_app(Settings(environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        return await c.options("/v1/tasks", headers={**PREFLIGHT, "Origin": origin})


@pytest.mark.asyncio
async def test_preflight_allows_configured_web_origin() -> None:
    r = await _preflight("http://localhost:3000")
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
    allowed = r.headers["access-control-allow-headers"].lower()
    assert {"authorization", "content-type", "idempotency-key"} <= set(allowed.split(", "))


@pytest.mark.asyncio
async def test_preflight_rejects_other_origin() -> None:
    r = await _preflight("https://evil.example")
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
async def test_preflight_allows_mutating_methods_for_saved_and_contexts(method: str) -> None:
    app = create_app(Settings(environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        r = await c.options(
            "/v1/saved/x", headers={**PREFLIGHT, "Access-Control-Request-Method": method}
        )
    assert r.status_code == 200
    assert method in r.headers["access-control-allow-methods"]
