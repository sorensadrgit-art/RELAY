from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.auth import Principal, current_principal
from relay_api.db import owner_transaction
from relay_api.domain import saved
from relay_api.routers.tasks import engine
from relay_api.schemas import SavedList

router = APIRouter(prefix="/v1/saved", tags=["saved"])


@router.get("", response_model=SavedList)
async def get_saved(
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
    cursor: Annotated[str | None, Query(max_length=256)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SavedList:
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await saved.list_saved(conn, cursor, limit)


@router.put("/{task_id}", status_code=204, response_class=Response)
async def put_saved(
    task_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> Response:
    async with owner_transaction(eng, principal.owner_id) as conn:
        await saved.save(conn, principal.owner_id, task_id)
    return Response(status_code=204)


@router.delete("/{task_id}", status_code=204, response_class=Response)
async def delete_saved(
    task_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> Response:
    async with owner_transaction(eng, principal.owner_id) as conn:
        await saved.unsave(conn, task_id)
    return Response(status_code=204)
