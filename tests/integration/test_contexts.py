"""POST/GET/DELETE /v1/contexts and attaching artifacts to a task (spec M02, M04;
audit G-6). Uploads are raw image bytes; the stored copy is the stripped copy."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.images import MAX_BYTES, strip_metadata
from tests.conftest import MintToken
from tests.unit.test_images import EXIF_PNG, TEXT_PNG, jpeg, png


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _upload(
    client: httpx.AsyncClient, token: str, data: bytes, media_type: str = "image/png"
) -> httpx.Response:
    return await client.post(
        "/v1/contexts", content=data, headers={**_auth(token), "Content-Type": media_type}
    )


async def _row(admin_engine: AsyncEngine, artifact_id: str) -> object:
    async with admin_engine.connect() as conn:
        return (
            await conn.execute(
                text(
                    "SELECT owner_id, task_id, media_type, byte_size, width, height, bytes, "
                    "expires_at FROM context_artifacts WHERE id = :i"
                ),
                {"i": artifact_id},
            )
        ).first()


async def _count(admin_engine: AsyncEngine, table: str = "context_artifacts") -> int:
    async with admin_engine.connect() as conn:
        return int((await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one())  # noqa: S608


async def test_upload_stores_the_stripped_bytes(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    owner = uuid.uuid4()
    data = png(640, 480, extra=[TEXT_PNG, EXIF_PNG])
    r = await _upload(api_client, mint_token(owner), data)
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["media_type"], body["width"], body["height"]) == ("image/png", 640, 480)
    row = await _row(admin_engine, body["id"])
    assert row is not None
    assert bytes(row.bytes) == strip_metadata(data)
    assert body["byte_size"] == len(strip_metadata(data)) == row.byte_size
    assert row.owner_id == owner and row.task_id is None
    assert timedelta(hours=23) < row.expires_at - datetime.now(UTC) <= timedelta(hours=24)
    assert body["expires_at"].startswith(row.expires_at.strftime("%Y-%m-%dT%H:%M"))


async def test_claimed_type_must_match_sniffed_type(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    r = await _upload(api_client, mint_token(), png(), media_type="image/jpeg")
    assert r.status_code == 415
    assert r.json()["code"] == "UNSUPPORTED_CONTEXT_TYPE"
    r = await _upload(
        api_client, mint_token(), b"%PDF-1.7 not an image", media_type="application/pdf"
    )
    assert r.status_code == 415
    assert await _count(admin_engine) == 0


async def test_oversized_upload_is_refused_before_storage(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    r = await _upload(api_client, mint_token(), b"\x89PNG\r\n\x1a\n" + b"\x00" * MAX_BYTES)
    assert r.status_code == 413
    assert r.json()["code"] == "CONTEXT_TOO_LARGE"
    assert await _count(admin_engine) == 0


async def test_dimensions_over_4096_are_invalid(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    r = await _upload(api_client, mint_token(), jpeg(4097, 10), media_type="image/jpeg")
    assert r.status_code == 422
    assert r.json()["code"] == "CONTEXT_INVALID"
    assert await _count(admin_engine) == 0


async def test_sixth_unattached_artifact_hits_the_limit(
    api_client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    token = mint_token()
    for _ in range(5):
        assert (await _upload(api_client, token, png())).status_code == 201
    r = await _upload(api_client, token, png())
    assert r.status_code == 409
    assert r.json()["code"] == "CONTEXT_LIMIT"


async def test_other_owner_cannot_read_or_delete(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    mine, theirs = mint_token(), mint_token()
    artifact_id = (await _upload(api_client, mine, png())).json()["id"]
    assert (
        await api_client.get(f"/v1/contexts/{artifact_id}", headers=_auth(theirs))
    ).status_code == 404
    assert (
        await api_client.delete(f"/v1/contexts/{artifact_id}", headers=_auth(theirs))
    ).status_code == 404
    assert await _count(admin_engine) == 1
    r = await api_client.get(f"/v1/contexts/{artifact_id}", headers=_auth(mine))
    assert r.status_code == 200 and r.json()["id"] == artifact_id
    assert "bytes" not in r.json()
    assert (
        await api_client.delete(f"/v1/contexts/{artifact_id}", headers=_auth(mine))
    ).status_code == 204
    assert await _count(admin_engine) == 0
    assert (
        await api_client.get(f"/v1/contexts/{artifact_id}", headers=_auth(mine))
    ).status_code == 404


async def test_expired_artifact_is_gone(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    token = mint_token()
    artifact_id = (await _upload(api_client, token, png())).json()["id"]
    async with admin_engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE context_artifacts SET expires_at = now() - interval '1 minute' "
                "WHERE id = :i"
            ),
            {"i": artifact_id},
        )
    assert (
        await api_client.get(f"/v1/contexts/{artifact_id}", headers=_auth(token))
    ).status_code == 404
    assert await _count(admin_engine) == 0  # swept, not just hidden


async def test_task_creation_attaches_own_artifacts(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    token = mint_token()
    artifact_id = (await _upload(api_client, token, png())).json()["id"]
    r = await api_client.post(
        "/v1/tasks",
        json={
            "objective": "What does this notice say about fees?",
            "context_artifact_ids": [artifact_id],
        },
        headers={**_auth(token), "Idempotency-Key": "ctx-attach-0001"},
    )
    assert r.status_code == 202, r.text
    row = await _row(admin_engine, artifact_id)
    assert row is not None and str(row.task_id) == r.json()["id"]
    async with admin_engine.connect() as conn:
        payload = await conn.scalar(
            text("SELECT payload FROM task_events WHERE task_id = :t AND seq = 1"),
            {"t": r.json()["id"]},
        )
    assert payload["context_artifact_ids"] == [artifact_id]


async def test_task_creation_rejects_foreign_or_attached_artifacts(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    mine, theirs = mint_token(), mint_token()
    foreign = (await _upload(api_client, theirs, png())).json()["id"]
    r = await api_client.post(
        "/v1/tasks",
        json={"objective": "read this", "context_artifact_ids": [foreign]},
        headers={**_auth(mine), "Idempotency-Key": "ctx-foreign-0001"},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "CONTEXT_NOT_FOUND"
    assert r.json()["details"] == {"ids": [foreign]}
    assert await _count(admin_engine, "tasks") == 0

    own = (await _upload(api_client, mine, png())).json()["id"]
    first = await api_client.post(
        "/v1/tasks",
        json={"objective": "read this", "context_artifact_ids": [own]},
        headers={**_auth(mine), "Idempotency-Key": "ctx-own-0001"},
    )
    assert first.status_code == 202
    async with admin_engine.begin() as conn:  # finish it so a second task is allowed
        await conn.execute(
            text("UPDATE tasks SET state = 'PARTIAL' WHERE id = :t"), {"t": first.json()["id"]}
        )
    again = await api_client.post(
        "/v1/tasks",
        json={"objective": "read this again", "context_artifact_ids": [own]},
        headers={**_auth(mine), "Idempotency-Key": "ctx-own-0002"},
    )
    assert again.status_code == 422
    assert again.json()["code"] == "CONTEXT_NOT_FOUND"


# Retention (Task 6): an artifact lives exactly as long as its task.


async def _attach(admin_engine: AsyncEngine, artifact_id: str, task_id: uuid.UUID) -> None:
    async with admin_engine.begin() as conn:
        await conn.execute(
            text("UPDATE context_artifacts SET task_id = :t WHERE id = :i"),
            {"t": task_id, "i": artifact_id},
        )


async def test_finished_task_purges_its_artifact_but_not_pending_ones(
    api_client: httpx.AsyncClient,
    mint_token: MintToken,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
) -> None:
    from relay_worker.main import run_once
    from tests.integration.slice import make_deps, seed_queued

    owner = uuid.uuid4()
    token = mint_token(owner)
    attached = (await _upload(api_client, token, png())).json()["id"]
    pending = (await _upload(api_client, token, png())).json()["id"]
    task_id = await seed_queued(admin_engine, owner)
    await _attach(admin_engine, attached, task_id)
    assert await run_once(worker_engine, make_deps(), "w-ret")
    async with admin_engine.connect() as conn:
        state = await conn.scalar(text("SELECT state FROM tasks WHERE id = :t"), {"t": task_id})
    assert state in {"VERIFIED", "PARTIAL", "BLOCKED"}
    assert (
        await api_client.get(f"/v1/contexts/{attached}", headers=_auth(token))
    ).status_code == 404
    assert (
        await api_client.get(f"/v1/contexts/{pending}", headers=_auth(token))
    ).status_code == 200


async def test_cancelled_idle_task_purges_its_artifact(
    api_client: httpx.AsyncClient, mint_token: MintToken, admin_engine: AsyncEngine
) -> None:
    from tests.integration.slice import seed_queued

    owner = uuid.uuid4()
    token = mint_token(owner)
    artifact_id = (await _upload(api_client, token, png())).json()["id"]
    task_id = await seed_queued(admin_engine, owner)
    await _attach(admin_engine, artifact_id, task_id)
    r = await api_client.post(f"/v1/tasks/{task_id}/cancellations", headers=_auth(token))
    assert r.status_code == 202 and r.json()["state"] == "CANCELLED", r.text
    assert await _row(admin_engine, artifact_id) is None


async def test_dead_job_purges_its_artifact(
    api_client: httpx.AsyncClient,
    mint_token: MintToken,
    admin_engine: AsyncEngine,
    worker_engine: AsyncEngine,
) -> None:
    from relay_worker.queue import fail as fail_job
    from relay_worker.queue import lease_job
    from tests.integration.slice import seed_queued

    owner = uuid.uuid4()
    token = mint_token(owner)
    artifact_id = (await _upload(api_client, token, png())).json()["id"]
    task_id = await seed_queued(admin_engine, owner)
    await _attach(admin_engine, artifact_id, task_id)
    async with worker_engine.begin() as conn:
        job = await lease_job(conn, "w-dead")
        assert job is not None
        await fail_job(conn, job.id, "w-dead", "boom", retry_in_s=None)
    async with admin_engine.connect() as conn:
        state = await conn.scalar(text("SELECT state FROM tasks WHERE id = :t"), {"t": task_id})
    assert state == "FAILED"
    assert await _row(admin_engine, artifact_id) is None


async def test_idle_worker_sweeps_expired_artifacts_of_absent_owners(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """The per-request sweep only reaches owners who come back; the worker's idle tick
    must remove every expired artifact (G-6: purged at 24 h)."""
    from relay_worker.main import run_once
    from tests.integration.slice import make_deps

    owner = uuid.uuid4()
    async with admin_engine.begin() as conn:
        await conn.execute(text("INSERT INTO profiles (owner_id) VALUES (:o)"), {"o": owner})
        await conn.execute(
            text(
                "INSERT INTO context_artifacts (owner_id, media_type, byte_size, width, height, "
                "bytes, expires_at) VALUES (:o, 'image/png', 1, 1, 1, '\\\\x00'::bytea, "
                "now() - interval '1 minute')"
            ),
            {"o": owner},
        )
    assert not await run_once(
        worker_engine, make_deps(), "w-sweep", sweep_interval_s=0
    )  # nothing queued; sweep_interval_s=0 forces the retention sweep
    assert await _count(admin_engine) == 0


async def test_sixth_upload_is_refused_before_the_body_is_read(
    api_client: httpx.AsyncClient, mint_token: MintToken
) -> None:
    token = mint_token()
    for _ in range(5):
        assert (await _upload(api_client, token, png())).status_code == 201

    async def body() -> AsyncIterator[bytes]:
        raise AssertionError("body was read before the cap check")
        yield b""  # makes this an async generator; never reached

    r = await api_client.post(
        "/v1/contexts",
        content=body(),
        headers={**_auth(token), "Content-Type": "image/png", "Content-Length": "100"},
    )
    assert r.status_code == 409
    assert r.json()["code"] == "CONTEXT_LIMIT"
