"""How many tasks may start per UTC day: per person and for everyone together. A number that is not
set means no limit, and then nothing is counted or stored for it.

The counts are kept apart from the tasks, without a link to the profile: deleting a task or an
account must not give the day's tasks back. The worker's sweep removes them once the day is over."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from relay_api.errors import ApiError
from relay_api.settings import Settings

_TODAY = "(now() AT TIME ZONE 'UTC')::date"


@dataclass(frozen=True)
class DailyLimits:
    per_person: int | None
    total: int | None

    @classmethod
    def of(cls, settings: Settings) -> "DailyLimits":
        return cls(settings.daily_tasks_per_person, settings.daily_tasks_total)


async def count_task(conn: AsyncConnection, owner_id: UUID, limits: DailyLimits) -> None:
    """Count one new task, or refuse it with 429. Call it in the transaction that creates the task:
    a refusal by the second limit, or a later error, rolls the counts back. The day's total row
    stays locked until that transaction ends, so requests at the same moment cannot pass it."""
    if limits.per_person is not None:
        counted = await conn.scalar(
            text(
                "INSERT INTO daily_task_counts AS c (day, owner_id, count) "  # noqa: S608
                f"VALUES ({_TODAY}, :o, 1) ON CONFLICT (day, owner_id) "
                "DO UPDATE SET count = c.count + 1 WHERE c.count < :max RETURNING count"
            ),
            {"o": owner_id, "max": limits.per_person},
        )
        if counted is None:
            raise await _refusal(
                conn,
                "DAILY_LIMIT_PERSON",
                f"You have used all your requests for today (limit: {limits.per_person}).",
                {"limit": limits.per_person},
            )
    if limits.total is not None:
        counted = await conn.scalar(
            text(
                "INSERT INTO daily_task_totals AS c (day, count) "  # noqa: S608
                f"VALUES ({_TODAY}, 1) ON CONFLICT (day) "
                "DO UPDATE SET count = c.count + 1 WHERE c.count < :max RETURNING count"
            ),
            {"max": limits.total},
        )
        if counted is None:
            raise await _refusal(
                conn, "DAILY_LIMIT_TOTAL", "RELAY has reached its limit for today.", {}
            )


async def tasks_today(conn: AsyncConnection, owner_id: UUID) -> int:
    n = await conn.scalar(
        text(
            f"SELECT count FROM daily_task_counts WHERE day = {_TODAY} AND owner_id = :o"  # noqa: S608
        ),
        {"o": owner_id},
    )
    return int(n or 0)


async def _refusal(
    conn: AsyncConnection, code: str, message: str, details: dict[str, int]
) -> ApiError:
    seconds = await conn.scalar(
        text(
            f"SELECT ceil(extract(epoch FROM ({_TODAY} + 1)::timestamp "  # noqa: S608
            "- (now() AT TIME ZONE 'UTC')))"
        )
    )
    wait = max(int(seconds or 0), 1)
    hours = -(-wait // 3600)
    again = f"Try again in about {hours} hour{'s' if hours > 1 else ''}."
    return ApiError(429, code, f"{message} {again}", details, {"Retry-After": str(wait)})
