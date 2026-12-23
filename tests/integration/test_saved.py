"""GET /v1/tasks/{id}/receipt and the saved-receipts list (spec §4 receipts, §8 keep)."""

import json
import uuid
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_worker.main import run_once
from tests.conftest import MintToken
from tests.integration.slice import make_deps, seed_queued

RECEIPT = {
    "status": "PARTIAL",
    "confirmed": [
        {
            "field": "program_name",
            "value": "Summer Soccer",
            "excerpt": "Summer Soccer",
            "evidence_id": str(uuid.uuid4()),
            "kind": "text",
            "url": "https://fixture.example/",
            "retrieved_at": "2026-12-23T12:00:00Z",
        }
    ],
    "uncertain": [],
    "missing": [{"field": "fee", "value": "Not published"}],
    "next_action": {"label": "Open registration", "url": "https://fixture.example/register"},
}


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _seed_finished(
    admin_engine: AsyncEngine, owner: uuid.UUID, objective: str = "seeded", state: str = "PARTIAL"
) -> uuid.UUID:
    task_id = await seed_queued(admin_engine, owner, objective=objective)
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("UPDATE tasks SET state = :s WHERE id = :t"), {"s": state, "t": task_id}
        )
        if state in {"VERIFIED", "PARTIAL", "BLOCKED"}:
            await conn.execute(
                text(
                    "INSERT INTO receipts (task_id, status, confirmed, uncertain, missing, "
                    "next_action) VALUES (:t, :s, CAST(:c AS jsonb), '[]', CAST(:m AS jsonb), "
                    "CAST(:n AS jsonb))"
                ),
                {
                    "t": task_id,
                    "s": RECEIPT["status"],
                    "c": json.dumps(RECEIPT["confirmed"]),
                    "m": json.dumps(RECEIPT["missing"]),
                    "n": json.dumps(RECEIPT["next_action"]),
                },
            )
    return task_id


async def _saved_rows(admin_engine: AsyncEngine) -> list[Any]:
    async with admin_engine.connect() as conn:
        return list((await conn.execute(text("SELECT task_id FROM saved_receipts"))).all())


async def test_receipt_of_finished_task_equals_the_terminal_event(
    api_client: httpx.AsyncClient,
    mint_token: MintToken,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
) -> None:
    owner = uuid.uuid4()
    task_id = await seed_queued(admin_engine, owner)
    assert await run_once(worker_engine, make_deps(), "w-rcpt")
    r = await api_client.get(f"/v1/tasks/{task_id}/receipt", headers=_auth(mint_token(owner)))
    assert r.status_code == 200, r.text
    body = r.json()
    async with admin_engine.connect() as conn:
        payload = await conn.scalar(
            text(
                "SELECT payload FROM task_events WHERE task_id = :t "
                "AND type IN ('task.verified','task.partial','task.blocked')"
            ),
            {"t": task_id},
        )
    event_receipt = {k: v for k, v in payload["receipt"].items() if k != "blocked_code"}
    assert {k: body[k] for k in event_receipt} == event_receipt
    assert body["task_id"] == str(task_id) and body["created_at"]


async def test_receipt_of_running_task_is_not_ready(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    task_id = await _seed_finished(admin_engine, owner, state="RUNNING")
    r = await api_client.get(f"/v1/tasks/{task_id}/receipt", headers=_auth(mint_token(owner)))
    assert r.status_code == 404
    assert r.json()["code"] == "RECEIPT_NOT_READY"


async def test_receipt_of_other_owner_is_not_found(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    task_id = await _seed_finished(admin_engine, uuid.uuid4())
    r = await api_client.get(f"/v1/tasks/{task_id}/receipt", headers=_auth(mint_token()))
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"


async def test_save_twice_keeps_one_row(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    token = mint_token(owner)
    task_id = await _seed_finished(admin_engine, owner)
    for _ in range(2):
        assert (
            await api_client.put(f"/v1/saved/{task_id}", headers=_auth(token))
        ).status_code == 204
    assert len(await _saved_rows(admin_engine)) == 1


async def test_save_needs_a_receipt_and_ownership(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    unfinished = await _seed_finished(admin_engine, owner, state="RUNNING")
    r = await api_client.put(f"/v1/saved/{unfinished}", headers=_auth(mint_token(owner)))
    assert r.status_code == 404 and r.json()["code"] == "RECEIPT_NOT_READY"
    theirs = await _seed_finished(admin_engine, uuid.uuid4())
    r = await api_client.put(f"/v1/saved/{theirs}", headers=_auth(mint_token(owner)))
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert await _saved_rows(admin_engine) == []


async def test_list_saved_newest_first_with_cursor(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    token = mint_token(owner)
    ids = [await _seed_finished(admin_engine, owner, objective=f"task {i}") for i in range(3)]
    for i, task_id in enumerate(ids):
        assert (
            await api_client.put(f"/v1/saved/{task_id}", headers=_auth(token))
        ).status_code == 204
        async with admin_engine.begin() as conn:  # distinct, known order: ids[2] newest
            await conn.execute(
                text(
                    "UPDATE saved_receipts SET saved_at = now() - make_interval(mins => :m) "
                    "WHERE task_id = :t"
                ),
                {"m": 10 - i, "t": task_id},
            )
    other = await _seed_finished(admin_engine, uuid.uuid4())
    await api_client.put(f"/v1/saved/{other}", headers=_auth(mint_token()))

    first = await api_client.get("/v1/saved", params={"limit": 2}, headers=_auth(token))
    assert first.status_code == 200, first.text
    page = first.json()
    assert [i["task_id"] for i in page["items"]] == [str(ids[2]), str(ids[1])]
    assert page["items"][0] == {
        "task_id": str(ids[2]),
        "objective": "task 2",
        "status": "PARTIAL",
        "saved_at": page["items"][0]["saved_at"],
    }
    assert page["next_cursor"]
    second = await api_client.get(
        "/v1/saved", params={"limit": 2, "cursor": page["next_cursor"]}, headers=_auth(token)
    )
    assert [i["task_id"] for i in second.json()["items"]] == [str(ids[0])]
    assert second.json()["next_cursor"] is None


async def test_unsave_then_unsave_again(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    token = mint_token(owner)
    task_id = await _seed_finished(admin_engine, owner)
    assert (await api_client.put(f"/v1/saved/{task_id}", headers=_auth(token))).status_code == 204
    assert (
        await api_client.delete(f"/v1/saved/{task_id}", headers=_auth(token))
    ).status_code == 204
    r = await api_client.delete(f"/v1/saved/{task_id}", headers=_auth(token))
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert await _saved_rows(admin_engine) == []


async def test_task_read_reports_saved_flag(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    token = mint_token(owner)
    task_id = await _seed_finished(admin_engine, owner)
    r = await api_client.get(f"/v1/tasks/{task_id}", headers=_auth(token))
    assert r.status_code == 200 and r.json()["saved"] is False
    assert (await api_client.put(f"/v1/saved/{task_id}", headers=_auth(token))).status_code == 204
    r = await api_client.get(f"/v1/tasks/{task_id}", headers=_auth(token))
    assert r.json()["saved"] is True
    items = (await api_client.get("/v1/tasks", headers=_auth(token))).json()["items"]
    assert [t["saved"] for t in items if t["id"] == str(task_id)] == [True]
    other = _auth(mint_token(uuid.uuid4()))
    assert (await api_client.get("/v1/tasks", headers=other)).json()["items"] == []
