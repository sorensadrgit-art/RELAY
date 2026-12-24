"""Context artifacts (screenshots): stored stripped, owner-scoped by RLS, attached
to at most one task, gone at task end or after 24 h."""

from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncConnection

from relay_api.errors import ApiError
from relay_api.images import MAX_SIDE, ImageError, sniff, strip_metadata
from relay_api.schemas import ContextArtifactRead

UNATTACHED_LIMIT = 5  # a task takes at most 5 artifacts (TaskCreate.context_artifact_ids)
_COLUMNS = "id, media_type, byte_size, width, height, created_at, expires_at"
_INSERT = (
    "INSERT INTO context_artifacts (owner_id, media_type, byte_size, width, height, bytes) "  # noqa: S608
    f"VALUES (:o, :m, :n, :w, :h, :b) RETURNING {_COLUMNS}"
)
_SELECT = f"SELECT {_COLUMNS} FROM context_artifacts WHERE id = :i"  # noqa: S608


async def check_limit(conn: AsyncConnection, owner_id: UUID) -> None:
    """Refuse a sixth pending upload. `store` repeats this under the profile lock;
    this early call lets the router answer before reading the body."""
    unattached = await conn.scalar(
        text("SELECT count(*) FROM context_artifacts WHERE owner_id = :o AND task_id IS NULL"),
        {"o": owner_id},
    )
    if int(unattached or 0) >= UNATTACHED_LIMIT:
        raise ApiError(409, "CONTEXT_LIMIT", f"At most {UNATTACHED_LIMIT} pending uploads")


async def sweep_expired(conn: AsyncConnection) -> int:
    """Delete expired rows visible to this connection (the owner's under RLS)."""
    result = await conn.execute(text("DELETE FROM context_artifacts WHERE expires_at <= now()"))
    return int(result.rowcount)


async def store(
    conn: AsyncConnection, owner_id: UUID, media_type: str, data: bytes
) -> ContextArtifactRead:
    try:
        info = sniff(data)
    except ImageError as exc:
        status = 415 if exc.code == "UNSUPPORTED_CONTEXT_TYPE" else 422
        raise ApiError(status, exc.code, "The upload is not a supported image") from exc
    if info.media_type != media_type:
        raise ApiError(415, "UNSUPPORTED_CONTEXT_TYPE", "Content-Type does not match the image")
    if info.width > MAX_SIDE or info.height > MAX_SIDE:
        raise ApiError(422, "CONTEXT_INVALID", f"Images must be at most {MAX_SIDE} px per side")
    stripped = strip_metadata(data)
    await conn.execute(
        text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner_id}
    )
    # Lock the owner's profile row to serialize the limit check and the insert.
    await conn.execute(
        text("SELECT 1 FROM profiles WHERE owner_id = :o FOR UPDATE"), {"o": owner_id}
    )
    await check_limit(conn, owner_id)
    row = (
        await conn.execute(
            text(_INSERT),
            {
                "o": owner_id,
                "m": info.media_type,
                "n": len(stripped),
                "w": info.width,
                "h": info.height,
                "b": stripped,
            },
        )
    ).one()
    return ContextArtifactRead.model_validate(dict(row._mapping))


async def read(conn: AsyncConnection, artifact_id: UUID) -> ContextArtifactRead | None:
    row = (
        await conn.execute(
            text(_SELECT),
            {"i": artifact_id},
        )
    ).first()
    return None if row is None else ContextArtifactRead.model_validate(dict(row._mapping))


async def delete(conn: AsyncConnection, artifact_id: UUID) -> bool:
    result = await conn.execute(
        text("DELETE FROM context_artifacts WHERE id = :i"), {"i": artifact_id}
    )
    return result.rowcount == 1


async def attach(conn: AsyncConnection, task_id: UUID, ids: list[UUID]) -> None:
    """Bind the owner's pending artifacts to a new task; any id that is not the
    owner's, already attached or expired fails the whole request (422)."""
    if not ids:
        return
    attached = (
        await conn.execute(
            text(
                "UPDATE context_artifacts SET task_id = :t WHERE id IN :ids "
                "AND task_id IS NULL AND expires_at > now() RETURNING id"
            ).bindparams(bindparam("ids", expanding=True)),
            {"t": task_id, "ids": list(set(ids))},
        )
    ).scalars()
    missing = set(ids) - set(attached)
    if missing:
        raise ApiError(
            422,
            "CONTEXT_NOT_FOUND",
            "A context upload is missing, expired or already used",
            details={"ids": sorted(str(i) for i in missing)},
        )


async def purge_for_task(conn: AsyncConnection, task_id: UUID) -> int:
    result = await conn.execute(
        text("DELETE FROM context_artifacts WHERE task_id = :t"), {"t": task_id}
    )
    return int(result.rowcount)
