"""NAVIGATE, COMPARE and EXTRACT through the fixture pipeline (spec M07, M11).
Each host is a fixture page; DNS resolves everything to one public address."""

import dataclasses
import json
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_worker.main import run_once
from relay_worker.providers.model import Intent
from tests.integration.slice import FIXTURES, make_deps, seed_queued

HTML = {"content-type": "text/html; charset=utf-8"}


def _page(name: str) -> bytes:
    return (FIXTURES / "web" / name / "index.html").read_bytes()


def _serve(by_host: dict[str, str]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers=HTML, content=_page(by_host[request.headers["host"]]))

    return handler


class NeverSearch:
    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        raise AssertionError("search must not run for EXTRACT with a context url")


async def _receipt(admin_engine: AsyncEngine, task_id: uuid.UUID) -> Any:
    async with admin_engine.connect() as conn:
        return (
            await conn.execute(text("SELECT * FROM receipts WHERE task_id = :t"), {"t": task_id})
        ).one()


async def _actions(admin_engine: AsyncEngine, task_id: uuid.UUID) -> list[Any]:
    async with admin_engine.connect() as conn:
        return list(
            (
                await conn.execute(
                    text("SELECT state, result FROM tool_actions WHERE task_id = :t ORDER BY seq"),
                    {"t": task_id},
                )
            ).all()
        )


async def test_navigate_points_at_the_public_destination(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(
        admin_engine, objective="Where do I register my kid for spring tennis?"
    )
    deps = make_deps(handler=_serve({"fixture.example": "navigate_rec"}))
    assert await run_once(worker_engine, deps, "w-nav")
    receipt = await _receipt(admin_engine, task_id)
    assert receipt.status == "VERIFIED"
    assert receipt.next_action == {
        "label": "Open destination",
        "url": "https://fixture.example/register",
    }
    [claim] = receipt.confirmed
    assert claim["kind"] == "url" and claim["url"] == "https://fixture.example/programs"


async def test_navigate_never_hands_out_a_private_destination(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(admin_engine, objective="[private] staff console link")
    deps = make_deps(handler=_serve({"fixture.example": "navigate_rec"}))
    assert await run_once(worker_engine, deps, "w-priv")
    receipt = await _receipt(admin_engine, task_id)
    assert receipt.status == "PARTIAL"
    assert receipt.confirmed == []
    [claim] = receipt.uncertain
    assert claim["value"] == "http://10.0.0.5/admin"
    [action] = await _actions(admin_engine, task_id)
    assert [v["reason"] for v in action.result["verified"]] == ["destination not public"]
    assert receipt.next_action["url"] != "http://10.0.0.5/admin"


async def test_compare_two_pages_verified_from_two_sources(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(admin_engine, objective="Compare Riverside and Hilltop camps")
    deps = make_deps(handler=_serve({"camp-a.example": "camp_a", "camp-b.example": "camp_b"}))
    assert await run_once(worker_engine, deps, "w-cmp")
    receipt = await _receipt(admin_engine, task_id)
    assert receipt.status == "VERIFIED", receipt.uncertain
    assert {c["field"] for c in receipt.confirmed} == {
        "option1_name",
        "option1_fee",
        "option2_name",
        "option2_fee",
    }
    assert {c["url"] for c in receipt.confirmed} == {
        "https://camp-a.example/",
        "https://camp-b.example/",
    }
    assert len(await _actions(admin_engine, task_id)) == 2


async def test_compare_conflicting_fee_is_uncertain(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(admin_engine, objective="Compare Riverside and Hilltop camps")
    deps = make_deps(handler=_serve({"camp-a.example": "camp_a", "camp-b.example": "camp_b_late"}))
    assert await run_once(worker_engine, deps, "w-cmp2")
    receipt = await _receipt(admin_engine, task_id)
    assert receipt.status == "PARTIAL"
    assert {c["field"] for c in receipt.confirmed} == {
        "option1_name",
        "option1_fee",
        "option2_name",
    }
    assert sorted(c["value"] for c in receipt.uncertain) == ["$150", "$175"]
    assert receipt.missing == []


async def test_extract_reads_only_the_given_page(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(
        admin_engine,
        objective="Extract the deadline and what documents I need from this notice",
        context_url="https://notice.example/scholarship",
    )
    deps = make_deps(handler=_serve({"notice.example": "extract_notice"}))
    deps.search = NeverSearch()
    assert await run_once(worker_engine, deps, "w-ext")
    receipt = await _receipt(admin_engine, task_id)
    assert receipt.status == "PARTIAL"
    assert {c["field"] for c in receipt.confirmed} == {
        "deadline",
        "documents_required",
        "contact_phone",
    }
    assert receipt.uncertain == []
    assert receipt.missing == [{"field": "eligibility", "value": "Not published"}]
    assert len(await _actions(admin_engine, task_id)) == 1


@pytest.mark.parametrize(
    "name", ["navigate_rec", "camp_a", "camp_b", "camp_b_late", "extract_notice"]
)
def test_fixture_pages_exist(name: str) -> None:
    assert Path(FIXTURES / "web" / name / "index.html").is_file()


# --- P0: a multi-part "where do I" request must prove every part (heldout navigate-2) ---

_MUSEUM_PAGE = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Visit | Museum of Wonder</title></head>
<body>
  <main>
    <h1>Plan your visit</h1>
    <p>We are open daily, 10 am - 5 pm.</p>
    <p>General admission: Adults $25, Children $12.</p>
    <p><a href="https://museum.example/tickets">Buy tickets</a> online in advance.</p>
  </main>
</body>
</html>"""


def _museum_transport(plan_fields: list[str], page_claims: list[dict[str, str]]) -> Any:
    """A fake Gemini: proposes a multi-part NAVIGATE plan with fact fields; from a page it
    proposes only the claims listed (the model's own honest reading of the page)."""

    def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        if "<<<PAGE" not in sent:
            body = {
                "task_type": "NAVIGATE",
                "success_predicate": [*plan_fields],
                "clarification": None,
            }
        else:
            body = {"claims": page_claims}
        return httpx.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(body)}]}}]}
        )

    return httpx.MockTransport(handler)


def _museum_deps(plan_fields: list[str], page_claims: list[dict[str, str]]) -> Any:
    from relay_worker.providers.gemini import GeminiModelProvider

    deps = make_deps(handler=lambda r: httpx.Response(200, headers=HTML, content=_MUSEUM_PAGE))
    return dataclasses.replace(
        deps,
        model=GeminiModelProvider("k", "m", transport=_museum_transport(plan_fields, page_claims)),
    )


async def test_multipoint_navigate_partial_when_a_requested_fact_is_unproven(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """heldout navigate-2 (the third live run's only false VERIFIED): the question asked
    for the museum's hours AND ticket prices; the page had prices but only that day's
    hours. The receipt must be PARTIAL, never VERIFIED, until every requested fact is
    proven. RED on dcfe48a: the intent layer forces the predicate to destination_url only,
    so a page that proves only the destination scores VERIFIED."""

    task_id = await seed_queued(
        admin_engine,
        objective="Where do I check the Museum of Wonder's hours and ticket prices?",
    )
    deps = _museum_deps(
        ["destination_url", "museum_hours", "ticket_prices"],
        [
            {
                "field": "destination_url",
                "value": "https://museum.example/tickets",
                "excerpt": "https://museum.example/tickets",
            },
            {
                "field": "ticket_prices",
                "value": "Adults $25, Children $12",
                "excerpt": "General admission: Adults $25, Children $12.",
            },
        ],
    )
    assert await run_once(worker_engine, deps, "w-nav2")
    receipt = await _receipt(admin_engine, task_id)
    assert receipt.status == "PARTIAL", "a partial answer must not count as VERIFIED"
    confirmed = {c["field"] for c in receipt.confirmed}
    assert confirmed == {"destination_url", "ticket_prices"}
    missing = [m["field"] for m in receipt.missing]
    assert missing == ["museum_hours"]
    # next_action still opens the destination
    assert receipt.next_action["label"] == "Open destination"


async def test_multipoint_navigate_verified_when_every_requested_fact_is_proven(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    task_id = await seed_queued(
        admin_engine,
        objective="Where do I check the Museum of Wonder's hours and ticket prices?",
    )
    deps = _museum_deps(
        ["destination_url", "museum_hours", "ticket_prices"],
        [
            {
                "field": "destination_url",
                "value": "https://museum.example/tickets",
                "excerpt": "https://museum.example/tickets",
            },
            {
                "field": "museum_hours",
                "value": "10 am - 5 pm",
                "excerpt": "We are open daily, 10 am - 5 pm.",
            },
            {
                "field": "ticket_prices",
                "value": "Adults $25, Children $12",
                "excerpt": "General admission: Adults $25, Children $12.",
            },
        ],
    )
    assert await run_once(worker_engine, deps, "w-nav2b")
    receipt = await _receipt(admin_engine, task_id)
    assert receipt.status == "VERIFIED"
    assert {c["field"] for c in receipt.confirmed} == {
        "destination_url",
        "museum_hours",
        "ticket_prices",
    }
