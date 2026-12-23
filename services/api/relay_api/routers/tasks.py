from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.auth import Principal, current_principal
from relay_api.db import owner_transaction
from relay_api.domain.states import TaskState
from relay_api.domain.tasks import create_task, list_tasks, read_task
from relay_api.errors import ApiError
from relay_api.schemas import TaskCreate, TaskList, TaskRead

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


@router.get("/{task_id}", response_model=TaskRead)
async def get_task(
    task_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> TaskRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        task = await read_task(conn, task_id)
    if task is None:  # RLS hides other owners' rows, so this is also the "not yours" answer
        raise ApiError(404, "NOT_FOUND", "Task not found")
    return task


@router.get("", response_model=TaskList)
async def get_tasks(
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
    state: Annotated[TaskState | None, Query()] = None,
    cursor: Annotated[str | None, Query(max_length=256)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> TaskList:
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await list_tasks(conn, principal.owner_id, state, cursor, limit)
