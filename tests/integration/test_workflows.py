"""NAVIGATE, COMPARE and EXTRACT through the fixture pipeline (spec M07, M11).
Each host is a fixture page; DNS resolves everything to one public address."""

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
