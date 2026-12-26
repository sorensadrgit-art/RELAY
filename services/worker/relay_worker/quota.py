"""Hard stops for the free plans: Gemini requests per day and Tavily credits per month.

Each request is counted before it is sent, retries included, in one row that all workers share,
so requests at the same moment cannot pass the limit. If the count cannot be written, nothing is
sent. No limit set means nothing is counted."""

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


@dataclass(frozen=True)
class ProviderQuota:
    engine: AsyncEngine
    provider: str
    limit: int
    period: str  # SQL for the first day of the running period

    @classmethod
    def gemini(cls, engine: AsyncEngine, per_day: int) -> "ProviderQuota":
        # Google starts the day at midnight Pacific time.
        return cls(engine, "gemini", per_day, "(now() AT TIME ZONE 'America/Los_Angeles')::date")

    @classmethod
    def tavily(cls, engine: AsyncEngine, per_month: int) -> "ProviderQuota":
        month = "date_trunc('month', now() AT TIME ZONE 'UTC')::date"
        return cls(engine, "tavily", per_month, month)

    async def take(self) -> bool:
        """Count one request. False means the limit is reached: do not send it."""
        async with self.engine.begin() as conn:
            counted = await conn.scalar(
                text(
                    "INSERT INTO provider_usage AS u (provider, period, count) "  # noqa: S608
                    f"VALUES (:p, {self.period}, 1) ON CONFLICT (provider, period) "
                    "DO UPDATE SET count = u.count + 1 WHERE u.count < :max RETURNING count"
                ),
                {"p": self.provider, "max": self.limit},
            )
        return counted is not None
