"""Owner-scoped usage for the current calendar month (UTC). Counts and cents only."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.auth import Principal, current_principal
from relay_api.db import owner_transaction
from relay_api.domain.limits import tasks_today
from relay_api.routers.tasks import engine
from relay_api.schemas import UsageLimits, UsageRead
from relay_api.settings import Settings

router = APIRouter(prefix="/v1", tags=["usage"])


@router.get("/usage", response_model=UsageRead)
async def get_usage(
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    eng: Annotated[AsyncEngine, Depends(engine)],
) -> UsageRead:
    settings: Settings = request.app.state.settings
    now = datetime.now(UTC)
    period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    async with owner_transaction(eng, principal.owner_id) as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT count(t.id) AS tasks_created, "
                    "count(t.id) FILTER (WHERE t.state = 'VERIFIED') AS tasks_verified, "
                    "coalesce(sum(u.tool_actions), 0) AS tool_actions, "
                    "coalesce(sum(u.est_cost_cents), 0) AS est_cost_cents "
                    "FROM tasks t LEFT JOIN usage_ledger u ON u.task_id = t.id "
                    "WHERE t.owner_id = :o AND t.created_at >= :since"
                ),
                {"o": principal.owner_id, "since": period_start},
            )
        ).one()
        today = await tasks_today(conn, principal.owner_id)
    return UsageRead(
        period_start=period_start,
        tasks_created=int(row.tasks_created),
        tasks_verified=int(row.tasks_verified),
        tool_actions=int(row.tool_actions),
        est_cost_cents=int(row.est_cost_cents),
        tasks_today=today,
        limits=UsageLimits(
            active_tasks=1,
            tool_actions=settings.max_tool_actions,
            cost_cap_cents=settings.cost_cap_cents,
            daily_tasks=settings.daily_tasks_per_person,
        ),
    )
