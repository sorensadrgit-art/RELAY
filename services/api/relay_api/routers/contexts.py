"""Screenshot uploads. The body is the raw image (no multipart): the client sends
the Blob with its Content-Type, the server sniffs, caps, strips and stores it."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.auth import Principal, current_principal
from relay_api.db import owner_transaction
from relay_api.domain import contexts
from relay_api.errors import ApiError
from relay_api.images import MAX_BYTES, MEDIA_TYPES
from relay_api.routers.tasks import engine
from relay_api.schemas import ContextArtifactRead

router = APIRouter(prefix="/v1/contexts", tags=["contexts"])
_BINARY = {"schema": {"type": "string", "format": "binary"}}


async def _read_capped(request: Request) -> bytes:
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BYTES:
            raise ApiError(413, "CONTEXT_TOO_LARGE", f"Uploads are capped at {MAX_BYTES} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "",
    status_code=201,
    response_model=ContextArtifactRead,
    openapi_extra={"requestBody": {"required": True, "content": {m: _BINARY for m in MEDIA_TYPES}}},
)
async def post_context(
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
    content_type: Annotated[str | None, Header()] = None,
    content_length: Annotated[int | None, Header()] = None,
) -> ContextArtifactRead:
    media_type = (content_type or "").split(";")[0].strip().lower()
    if media_type not in MEDIA_TYPES:
        raise ApiError(415, "UNSUPPORTED_CONTEXT_TYPE", "Send a PNG, JPEG or WebP image")
    if content_length is None:
        raise ApiError(411, "LENGTH_REQUIRED", "Content-Length is required")
    if content_length > MAX_BYTES:
        raise ApiError(413, "CONTEXT_TOO_LARGE", f"Uploads are capped at {MAX_BYTES} bytes")
    async with owner_transaction(eng, principal.owner_id) as conn:
        await contexts.sweep_expired(conn)
        await contexts.check_limit(conn, principal.owner_id)
    data = await _read_capped(request)
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await contexts.store(conn, principal.owner_id, media_type, data)


@router.get("/{artifact_id}", response_model=ContextArtifactRead)
async def get_context(
    artifact_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> ContextArtifactRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        await contexts.sweep_expired(conn)
        artifact = await contexts.read(conn, artifact_id)
    if artifact is None:
        raise ApiError(404, "NOT_FOUND", "Context not found")
    return artifact


@router.delete("/{artifact_id}", status_code=204, response_class=Response)
async def delete_context(
    artifact_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> Response:
    async with owner_transaction(eng, principal.owner_id) as conn:
        await contexts.sweep_expired(conn)
        deleted = await contexts.delete(conn, artifact_id)
    if not deleted:
        raise ApiError(404, "NOT_FOUND", "Context not found")
    return Response(status_code=204)
