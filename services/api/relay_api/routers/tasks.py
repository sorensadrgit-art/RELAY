from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.auth import Principal, current_principal
from relay_api.db import owner_transaction
from relay_api.domain.events import event_stream, list_events
from relay_api.domain.limits import DailyLimits
from relay_api.domain.saved import read_receipt
from relay_api.domain.states import TaskState
from relay_api.domain.tasks import (
    cancel_task,
    create_task,
    delete_task,
    list_tasks,
    read_task,
    receive_input,
)
from relay_api.errors import ApiError
from relay_api.schemas import (
    CancellationRead,
    ReceiptRead,
    TaskCreate,
    TaskEventList,
    TaskInput,
    TaskList,
    TaskRead,
)

router = APIRouter(prefix="/v1/tasks", tags=["tasks"])


def idempotency_key(idempotency_key: Annotated[str | None, Header()] = None) -> str:
    if idempotency_key is None:
        raise ApiError(422, "IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key header is required")
    if not 8 <= len(idempotency_key) <= 128:
        raise ApiError(422, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key must be 8..128 chars")
    return idempotency_key


MAX_SEQ = 2**31 - 1  # task_events.seq is an integer column


def engine(request: Request) -> AsyncEngine:
    eng: AsyncEngine | None = request.app.state.engine
    if eng is None:
        raise ApiError(503, "DATABASE_UNAVAILABLE", "No database configured")
    return eng


@router.post("", status_code=202, response_model=TaskRead)
async def post_task(
    request: Request,
    body: TaskCreate,
    principal: Annotated[Principal, Depends(current_principal)],
    key: Annotated[str, Depends(idempotency_key)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> TaskRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        limits = DailyLimits.of(request.app.state.settings)
        return await create_task(conn, principal, body, key, limits)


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


@router.delete("/{task_id}", status_code=204, response_class=Response)
async def remove_task(
    task_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> Response:
    async with owner_transaction(eng, principal.owner_id) as conn:
        await delete_task(conn, task_id)
    return Response(status_code=204)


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


@router.get(
    "/{task_id}/events",
    response_model=TaskEventList,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def get_events(
    task_id: UUID,
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
    after: Annotated[int, Query(ge=0, le=MAX_SEQ)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    last_event_id: Annotated[int | None, Header(ge=0, le=MAX_SEQ)] = None,
) -> Response:
    """JSON page by default; with Accept: text/event-stream an SSE stream that resumes
    from Last-Event-ID (or ?after) and closes after a terminal-state event."""
    wants_sse = "text/event-stream" in request.headers.get("accept", "")
    async with owner_transaction(eng, principal.owner_id) as conn:
        if await read_task(conn, task_id) is None:
            raise ApiError(404, "NOT_FOUND", "Task not found")
        if not wants_sse:
            items = await list_events(conn, task_id, after, limit)
            page = TaskEventList(items=items, next_after=items[-1].seq if items else after)
            return JSONResponse(page.model_dump(mode="json"))
    start = max(after, last_event_id or 0)
    return StreamingResponse(
        event_stream(eng, principal.owner_id, task_id, start),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{task_id}/receipt", response_model=ReceiptRead)
async def get_receipt(
    task_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> ReceiptRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await read_receipt(conn, task_id)


@router.post("/{task_id}/inputs", status_code=202, response_model=TaskRead)
async def post_input(
    task_id: UUID,
    body: TaskInput,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> TaskRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await receive_input(conn, task_id, body)


@router.post("/{task_id}/cancellations", status_code=202, response_model=CancellationRead)
async def post_cancellation(
    task_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> CancellationRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await cancel_task(conn, task_id)
