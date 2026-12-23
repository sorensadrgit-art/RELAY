from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.auth import Principal, current_principal
from relay_api.db import owner_transaction
from relay_api.domain.tasks import create_task
from relay_api.errors import ApiError
from relay_api.schemas import TaskCreate, TaskRead

router = APIRouter(prefix="/v1/tasks", tags=["tasks"])


def idempotency_key(idempotency_key: Annotated[str | None, Header()] = None) -> str:
    if idempotency_key is None:
        raise ApiError(422, "IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key header is required")
    if not 8 <= len(idempotency_key) <= 128:
        raise ApiError(422, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key must be 8..128 chars")
    return idempotency_key


def engine(request: Request) -> AsyncEngine:
    eng: AsyncEngine | None = request.app.state.engine
    if eng is None:
        raise ApiError(503, "DATABASE_UNAVAILABLE", "No database configured")
    return eng


@router.post("", status_code=202, response_model=TaskRead)
async def post_task(
    body: TaskCreate,
    principal: Annotated[Principal, Depends(current_principal)],
    key: Annotated[str, Depends(idempotency_key)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> TaskRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await create_task(conn, principal, body, key)
