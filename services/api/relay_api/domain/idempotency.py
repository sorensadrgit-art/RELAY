"""Idempotency keyed on (owner, key); the payload hash decides replay vs. misuse."""

import hashlib
import json
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class New:
    pass


@dataclass(frozen=True)
class Existing:
    task_id: UUID


@dataclass(frozen=True)
class Mismatch:
    pass


ClaimResult = New | Existing | Mismatch


def payload_sha256(body: BaseModel) -> str:
    canonical = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


async def claim_idempotency(
    conn: AsyncConnection, owner_id: UUID, key: str, payload_sha256: str
) -> ClaimResult:
    """Caller must hold the owner's profile row lock (see tasks.create_task), which
    serializes concurrent claims; the record itself is written by record_idempotency
    once the task row exists (idempotency_records.task_id is NOT NULL)."""
    row = (
        await conn.execute(
            text(
                "SELECT payload_sha256, task_id FROM idempotency_records "
                "WHERE owner_id = :o AND key = :k"
            ),
            {"o": owner_id, "k": key},
        )
    ).first()
    if row is None:
        return New()
    if row.payload_sha256 != payload_sha256:
        return Mismatch()
    return Existing(task_id=row.task_id)


async def record_idempotency(
    conn: AsyncConnection, owner_id: UUID, key: str, payload_sha256: str, task_id: UUID
) -> None:
    await conn.execute(
        text(
            "INSERT INTO idempotency_records (owner_id, key, payload_sha256, task_id) "
            "VALUES (:o, :k, :h, :t)"
        ),
        {"o": owner_id, "k": key, "h": payload_sha256, "t": task_id},
    )
