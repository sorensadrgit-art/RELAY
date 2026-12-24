"""Admin controls (spec M17): feature flags and per-tool kill switches.
Reads nothing owned by users; every write lands in audit_events."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.auth import Principal, require_admin
from relay_api.domain.flags import KNOWN_FLAGS, read_flags, set_flag
from relay_api.errors import ApiError
from relay_api.routers.tasks import engine
from relay_api.schemas import FlagsRead, FlagWrite

router = APIRouter(prefix="/v1/admin", tags=["admin"])


@router.get("/flags", response_model=FlagsRead)
async def get_flags(
    principal: Annotated[Principal, Depends(require_admin)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> FlagsRead:
    async with eng.connect() as conn:
        return FlagsRead(flags=await read_flags(conn))


@router.put("/flags/{key}", response_model=FlagsRead)
async def put_flag(
    key: str,
    body: FlagWrite,
    principal: Annotated[Principal, Depends(require_admin)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> FlagsRead:
    if key not in KNOWN_FLAGS:
        raise ApiError(404, "NOT_FOUND", "Unknown flag")
    async with eng.begin() as conn:
        return FlagsRead(flags=await set_flag(conn, key, body.enabled, principal.owner_id))
