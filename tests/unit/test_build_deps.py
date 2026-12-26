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


def test_build_deps_wires_gemini_and_tavily_when_selected() -> None:
    from relay_worker.providers.gemini import GeminiModelProvider
    from relay_worker.providers.tavily import TavilySearchProvider

    settings = Settings(
        environment="test",
        model_provider="gemini",
        gemini_api_key="k",
        search_provider="tavily",
        tavily_api_key="t",
    )
    deps = build_deps(settings)
    assert isinstance(deps.model, GeminiModelProvider)
    assert isinstance(deps.search, TavilySearchProvider)
    assert deps.model.estimate_cost_cents("x") == settings.model_cost_cents


def test_a_live_provider_without_its_key_refuses_to_start() -> None:
    import pytest

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        build_deps(Settings(environment="test", model_provider="gemini"))
    with pytest.raises(RuntimeError, match="TAVILY_API_KEY"):
        build_deps(Settings(environment="test", search_provider="tavily"))


def test_provider_keys_never_appear_in_settings_repr_or_dump() -> None:
    s = Settings(environment="test", gemini_api_key="gm-secret-1", tavily_api_key="tv-secret-2")
    blob = repr(s) + str(s.model_dump()) + s.model_dump_json()
    assert "gm-secret-1" not in blob and "tv-secret-2" not in blob


@pytest.mark.parametrize(("environment", "limited"), [("staging", True), ("test", False)])
def test_the_worker_counts_provider_requests_and_follows_robots_txt(
    environment: str, limited: bool
) -> None:
    from relay_api.db import make_engine

    settings = Settings(
        environment=environment,  # type: ignore[arg-type]
        model_provider="gemini",
        search_provider="tavily",
        gemini_api_key="k",  # type: ignore[arg-type]
        tavily_api_key="k",  # type: ignore[arg-type]
    )
    deps = build_deps(settings, make_engine("postgresql+asyncpg://nobody@127.0.0.1:1/none"))
    assert deps.rules is not None
    for provider in (deps.model, deps.search):
        assert (vars(provider)["_take"] is not None) == limited
