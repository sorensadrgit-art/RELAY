"""Fixture web mode (e2e only) must never leave the test environment: it replaces
DNS and the transport, which would defeat the SSRF policy anywhere else."""

import httpx
import pytest

from relay_api.settings import Settings
from relay_worker.main import build_deps


def test_fixture_web_refused_outside_test_env() -> None:
    with pytest.raises(RuntimeError, match="fixture_web"):
        build_deps(Settings(environment="dev", fixture_web=True))


@pytest.mark.asyncio
async def test_fixture_web_serves_fixture_page_for_any_host() -> None:
    deps = build_deps(Settings(environment="test", fixture_web=True))
    assert isinstance(deps.transport, httpx.MockTransport)
    target = await deps.url_policy.resolve_and_check("https://fixture.example/")
    assert target.ip == "93.184.216.34"
    r = deps.transport.handle_request(
        httpx.Request("GET", "https://93.184.216.34/", headers={"Host": "fixture.example"})
    )
    assert r.status_code == 200 and b"Summer Soccer Skills Camp" in r.content


def test_default_deps_use_real_network() -> None:
    deps = build_deps(Settings(environment="test"))
    assert deps.transport is None


def test_browser_adapter_only_when_enabled() -> None:
    from relay_worker.browser import BrowserAdapter

    assert build_deps(Settings(environment="test")).browser is None
    assert isinstance(
        build_deps(Settings(environment="test", browser_enabled=True)).browser, BrowserAdapter
    )
