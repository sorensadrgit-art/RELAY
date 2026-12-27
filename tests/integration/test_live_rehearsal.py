"""The live benchmark run end to end, with fake Gemini and Tavily servers behind the real
adapters: what the one live run would write, when it works and when the quota runs out."""

import dataclasses
import itertools
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.settings import Settings
from relay_worker.main import build_deps
from relay_worker.policy import UrlPolicy
from relay_worker.providers.gemini import GeminiModelProvider
from relay_worker.providers.tavily import TavilySearchProvider
from scripts import benchmark
from tests.integration.conftest import WORKER_PASSWORD
from tests.integration.test_heldout_ceiling import CASES, UNRELATED, _oracle, _public, _site

Handler = Callable[[httpx.Request], httpx.Response]
# Two of each task type.
SAMPLE = [c for t in benchmark.TARGET for c in [x for x in CASES if x["task_type"] == t][:2]]
DAY_GONE = {
    "error": {
        "code": 429,
        "status": "RESOURCE_EXHAUSTED",
        "details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel"}]}],
    }
}


@pytest_asyncio.fixture(autouse=True)
async def _worker_password(admin_engine: AsyncEngine) -> AsyncIterator[None]:
    yield  # the benchmark sets its own password for the worker role
    async with admin_engine.begin() as conn:
        await conn.execute(text(f"ALTER ROLE relay_worker WITH PASSWORD '{WORKER_PASSWORD}'"))


async def _rehearse(
    monkeypatch: pytest.MonkeyPatch,
    admin_url: str,
    out: Path,
    gemini: Callable[[dict[str, Any]], Handler],
    tavily: Handler | None = None,
    site: Callable[[dict[str, Any]], httpx.MockTransport] = _site,
) -> str:
    """Run SAMPLE as `--live` does; deps are built once per case, in order."""
    cases = iter(SAMPLE)

    def deps(engine: AsyncEngine | None) -> Any:
        case = next(cases)
        found = {"results": [{"url": u} for u in [*case["sources"], UNRELATED]]}
        search = tavily or (lambda _r: httpx.Response(200, json=found))
        return dataclasses.replace(
            build_deps(Settings(environment="test"), engine),
            model=GeminiModelProvider("k", "m", transport=httpx.MockTransport(gemini(case))),
            search=TavilySearchProvider("k", transport=httpx.MockTransport(search)),
            url_policy=UrlPolicy(resolver=_public),
            transport=site(case),
        )

    monkeypatch.setattr(benchmark, "deps_for_live", deps)
    await benchmark.run(SAMPLE, admin_url, live=True, out=out)
    return out.read_text(encoding="utf-8")  # noqa: ASYNC240 - a small local file


def _perfect(case: dict[str, Any]) -> Handler:
    return _oracle(case).handler  # type: ignore[return-value]


async def test_a_clean_run_writes_a_complete_report(
    monkeypatch: pytest.MonkeyPatch, admin_url: str, tmp_path: Path
) -> None:
    report = await _rehearse(monkeypatch, admin_url, tmp_path / "heldout.md", _perfect)
    assert "INCOMPLETE" not in report and "provider failures" not in report
    assert "| total | 8 | 8 | 0 | 0 |" in report
    assert "false VERIFIED: 0" in report and "claim correctness: " in report


async def test_the_days_quota_running_out_stops_the_run_and_the_report_says_so(
    monkeypatch: pytest.MonkeyPatch, admin_url: str, tmp_path: Path
) -> None:
    sent = itertools.count(1)
    good = 7

    def gemini(case: dict[str, Any]) -> Handler:
        answer = _perfect(case)
        return lambda r: answer(r) if next(sent) <= good else httpx.Response(429, json=DAY_GONE)

    report = await _rehearse(monkeypatch, admin_url, tmp_path / "heldout.md", gemini)
    first, second = report.splitlines()[:2]
    assert first.startswith("INCOMPLETE: ") and "no gate can be read" in first
    assert second == (
        "stopped early: http 429 RESOURCE_EXHAUSTED per day: no later case can succeed"
    )
    # The rest of that one task may still try its other pages; no later task tries at all.
    assert next(sent) - 1 <= good + 3


async def test_a_used_up_search_plan_is_not_scored_as_wrong_answers(
    monkeypatch: pytest.MonkeyPatch, admin_url: str, tmp_path: Path
) -> None:
    detail = {"detail": {"error": "This request exceeds your plan's set usage limit."}}
    report = await _rehearse(
        monkeypatch,
        admin_url,
        tmp_path / "heldout.md",
        _perfect,
        lambda _r: httpx.Response(432, json=detail),
    )
    assert report.startswith(f"INCOMPLETE: {len(SAMPLE) - 1} of {len(SAMPLE)} cases not run")
    assert "stopped early: search http 432" in report


async def test_the_report_carries_no_page_or_reply_text(
    monkeypatch: pytest.MonkeyPatch,
    admin_url: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def gemini(_case: dict[str, Any]) -> Handler:
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps("SECRET PAGE TEXT")}]}}]}
        return lambda _r: httpx.Response(200, json=body)

    report = await _rehearse(monkeypatch, admin_url, tmp_path / "heldout.md", gemini)
    assert "unparseable reply" in report
    assert "SECRET PAGE TEXT" not in report + capsys.readouterr().out


def _third_case_only(change: Handler) -> Callable[[dict[str, Any]], httpx.MockTransport]:
    def site(case: dict[str, Any]) -> httpx.MockTransport:
        return httpx.MockTransport(change) if case is SAMPLE[2] else _site(case)

    return site


async def test_a_malformed_link_costs_nothing(
    monkeypatch: pytest.MonkeyPatch, admin_url: str, tmp_path: Path
) -> None:
    def site(case: dict[str, Any]) -> httpx.MockTransport:
        normal = _site(case).handler

        def serve(request: httpx.Request) -> httpx.Response:
            page = normal(request).text  # type: ignore[union-attr]
            page = page.replace("</main>", '<a href="http://[your-site]/">x</a></main>')
            return httpx.Response(200, headers={"content-type": "text/html"}, text=page)

        return httpx.MockTransport(serve)

    report = await _rehearse(monkeypatch, admin_url, tmp_path / "heldout.md", _perfect, None, site)
    assert "| total | 8 | 8 | 0 | 0 |" in report


async def test_a_crash_in_one_case_leaves_the_others_alone_and_is_named(
    monkeypatch: pytest.MonkeyPatch, admin_url: str, tmp_path: Path
) -> None:
    def broken(_request: httpx.Request) -> httpx.Response:
        raise RuntimeError("secret detail")

    report = await _rehearse(
        monkeypatch,
        admin_url,
        tmp_path / "heldout.md",
        _perfect,
        None,
        _third_case_only(broken),
    )
    assert "| total | 8 | 7 | 1 | 0 |" in report
    # heldout-navigate-2 (hours and ticket prices) reads PARTIAL with a destination-only
    # oracle: the F1 guard requires the objective's named facts, and the case's own page
    # cannot prove the hours (it says so in its checked list). That is the honest
    # outcome the third live run wanted; a perfect model listing the facts still scores
    # VERIFIED only when the page truly carries them.
    assert "statuses: CRASHED 1, PARTIAL 1, VERIFIED 6" in report
    assert "worker RuntimeError 1" in report and "secret detail" not in report


async def test_pages_that_could_not_be_read_are_reported_and_each_case_is_listed(
    monkeypatch: pytest.MonkeyPatch, admin_url: str, tmp_path: Path
) -> None:
    report = await _rehearse(
        monkeypatch,
        admin_url,
        tmp_path / "heldout.md",
        _perfect,
        None,
        _third_case_only(lambda _r: httpx.Response(403)),
    )
    assert "pages not read: http 403 " in report and "(in 1 of 8 cases)" in report
    listed = [line.strip() for line in report.split("## Cases")[1].splitlines() if line.strip()]
    assert [line.split(":")[0] for line in listed] == [c["id"] for c in SAMPLE]
    assert "http 403" in listed[2] and listed[2].split(": ")[1].startswith("FAIL")


async def test_a_failed_case_says_in_the_report_what_was_asked_confirmed_and_read(
    monkeypatch: pytest.MonkeyPatch, admin_url: str, tmp_path: Path
) -> None:
    """The first live run said only "missing: ...", so its causes had to be guessed."""

    def gemini(case: dict[str, Any]) -> Handler:
        answer = _perfect(case)

        def reply(request: httpx.Request) -> httpx.Response:
            sent = json.loads(request.content)["contents"][0]["parts"][0]["text"]
            if "<<<PAGE\n" not in sent:
                return answer(request)
            claims = [
                {"field": f, "value": "9 Made Up Lane", "excerpt": "Plan ahead"}
                for f in case["expect"]["confirmed"]
            ]
            part = {"text": json.dumps({"claims": claims})}
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [part]}}]})

        return reply

    report = await _rehearse(monkeypatch, admin_url, tmp_path / "heldout.md", gemini)
    lines = [line for line in report.splitlines() if ": FAIL (" in line]
    assert len(lines) == len(SAMPLE)
    for case, line in zip(SAMPLE, lines, strict=True):
        field = next(iter(case["expect"]["confirmed"]))
        assert "| asked " in line and field in line.split("| asked ")[1]
        assert "confirmed nothing; unconfirmed " in line
        why = "destination not public" if field == "destination_url" else "value not in excerpt"
        assert "='9 Made Up Lane' (" in line and why in line
        assert f"read {case['sources'][0].split('?')[0]}"[:30] in line
