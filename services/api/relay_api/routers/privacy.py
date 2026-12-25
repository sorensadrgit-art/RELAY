from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.auth import Principal, current_principal
from relay_api.db import owner_transaction
from relay_api.domain import privacy
from relay_api.routers.tasks import engine
from relay_api.schemas import DeletionRead, ExportRead

router = APIRouter(prefix="/v1/privacy", tags=["privacy"])


@router.post("/exports", response_model=ExportRead)
async def post_export(
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> ExportRead:
    async with owner_transaction(eng, principal.owner_id, snapshot=True) as conn:
        return await privacy.export(conn, principal.owner_id)


@router.post("/deletion-requests", status_code=202, response_model=DeletionRead)
async def post_deletion_request(
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> DeletionRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await privacy.delete_everything(conn, principal.owner_id)
