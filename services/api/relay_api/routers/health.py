import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.errors import ApiError
from relay_api.routers.tasks import engine

router = APIRouter(prefix="/v1", tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(eng: Annotated[AsyncEngine, Depends(engine)]) -> dict[str, str]:
    """Can this process serve a task? /health only says that it runs."""
    try:
        async with asyncio.timeout(3), eng.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError) as exc:  # TimeoutError is an OSError
        raise ApiError(503, "DATABASE_UNAVAILABLE", "The database did not answer") from exc
    return {"status": "ready"}
