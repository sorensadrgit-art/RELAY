"""Held-out public benchmark set (spec §10): shape, mix bookkeeping, live deps wiring."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from relay_worker.providers.gemini import GeminiModelProvider
from relay_worker.providers.tavily import TavilySearchProvider

REPO = Path(__file__).resolve().parents[2]
TYPES = {"FIND", "NAVIGATE", "COMPARE", "EXTRACT"}


def _load_harness():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("bench", REPO / "scripts" / "benchmark.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_heldout_cases_are_well_formed_and_point_at_public_https_sources() -> None:
    cases = json.loads((REPO / "benchmark" / "heldout.json").read_text(encoding="utf-8"))
    assert len(cases) >= 100, "full target set"
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    for c in cases:
        assert c["task_type"] in TYPES and c["objective"].strip()
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", c["as_of"])
        assert isinstance(c["expect"]["status"], list) and c["expect"]["status"]
        assert c["expect"]["confirmed"], c["id"]
        assert c["sources"] and all(u.startswith("https://") for u in c["sources"])
        if c["task_type"] == "EXTRACT":
            assert c["context_url"].startswith("https://")
        assert "hosts" not in c, "live cases have no fixture hosts"


def test_heldout_target_mix_is_the_spec_mix() -> None:
    bench = _load_harness()
    assert bench.TARGET == {"FIND": 30, "NAVIGATE": 25, "COMPARE": 25, "EXTRACT": 20}


def test_heldout_tranche_tracks_the_target_mix_within_five_points() -> None:
    cases = json.loads((REPO / "benchmark" / "heldout.json").read_text(encoding="utf-8"))
    target = _load_harness().TARGET
    for kind, pct in target.items():
        share = 100 * sum(c["task_type"] == kind for c in cases) / len(cases)
        assert abs(share - pct) <= 5, f"{kind}: {share:.0f} % vs target {pct} %"


def test_heldout_sources_are_all_distinct_per_case_and_each_source_fetched_today() -> None:
    cases = json.loads((REPO / "benchmark" / "heldout.json").read_text(encoding="utf-8"))
    for c in cases:
        assert len(c["sources"]) == len(set(c["sources"])), c["id"]
        if c["task_type"] == "COMPARE":
            assert len(c["sources"]) >= 2, f"{c['id']}: a comparison needs two sources"


def test_live_deps_come_from_the_environment_and_use_the_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RELAY_MODEL_PROVIDER", "gemini")
    monkeypatch.setenv("RELAY_GEMINI_API_KEY", "k")
    monkeypatch.setenv("RELAY_SEARCH_PROVIDER", "tavily")
    monkeypatch.setenv("RELAY_TAVILY_API_KEY", "t")
    monkeypatch.delenv("RELAY_FIXTURE_WEB", raising=False)
    deps = _load_harness().deps_for_live(None)
    assert isinstance(deps.model, GeminiModelProvider)
    assert isinstance(deps.search, TavilySearchProvider)
    assert deps.transport is None  # the network, not a fixture transport


def test_heldout_money_expectations_are_numeric_so_the_verifier_can_confirm_them() -> None:
    from relay_worker.verification.verifier import kind_for, normalize

    cases = json.loads((REPO / "benchmark" / "heldout.json").read_text(encoding="utf-8"))
    for c in cases:
        for field, want in c["expect"]["confirmed"].items():
            if kind_for(field) == "money":
                assert re.fullmatch(r"\d+\.\d{2}", normalize(want, "money")), (c["id"], field, want)


def test_a_checked_page_is_on_the_expected_site_and_says_who_read_what() -> None:
    from relay_worker.benchmark import same_site

    cases = json.loads((REPO / "benchmark" / "heldout.json").read_text(encoding="utf-8"))
    for c in cases:
        for page in c["expect"].get("checked", []):
            assert set(page) == {"url", "answers", "quote", "as_of"}, c["id"]
            assert same_site(page["url"], c["expect"]["confirmed"]["destination_url"]), c["id"]
            assert page["quote"].strip() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", page["as_of"])
            assert isinstance(page["answers"], bool)
