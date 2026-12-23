"""Accessibility switches stored on the profile (spec §3 Access)."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from relay_api.auth import Principal, current_principal
from relay_api.db import owner_transaction
from relay_api.routers.tasks import engine
from relay_api.schemas import PreferencesPatch, PreferencesRead

router = APIRouter(prefix="/v1/preferences", tags=["preferences"])


async def _read(conn: AsyncConnection, principal: Principal) -> PreferencesRead:
    stored = await conn.scalar(
        text(
            "INSERT INTO profiles (owner_id) VALUES (:o) "
            "ON CONFLICT (owner_id) DO UPDATE SET owner_id = EXCLUDED.owner_id "
            "RETURNING preferences"
        ),
        {"o": principal.owner_id},
    )
    return PreferencesRead.model_validate(stored or {})


@router.get("", response_model=PreferencesRead)
async def get_preferences(
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> PreferencesRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        return await _read(conn, principal)


@router.patch("", response_model=PreferencesRead)
async def patch_preferences(
    body: PreferencesPatch,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> PreferencesRead:
    async with owner_transaction(eng, principal.owner_id) as conn:
        current = await _read(conn, principal)
        patch_values = {
            k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None
        }
        merged = current.model_copy(update=patch_values)
        await conn.execute(
            text("UPDATE profiles SET preferences = CAST(:p AS jsonb) WHERE owner_id = :o"),
            {"p": json.dumps(merged.model_dump()), "o": principal.owner_id},
        )
    return merged
