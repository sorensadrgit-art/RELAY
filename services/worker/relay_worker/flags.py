"""Worker view of feature_flags (spec M17). Cached for ttl_s; a failed refresh keeps
the last known values so a database blip never fails a job or flips a switch."""

import logging
import time
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.domain.flags import DEFAULTS, read_flags

log = logging.getLogger(__name__)
Reader = Callable[[], Awaitable[dict[str, bool]]]


class FlagSource:
    def __init__(
        self, read: Reader, clock: Callable[[], float] = time.monotonic, ttl_s: float = 5.0
    ) -> None:
        self._read, self._clock, self._ttl = read, clock, ttl_s
        self._flags: dict[str, bool] = dict(DEFAULTS)
        self._loaded_at: float | None = None

    @classmethod
    def for_engine(cls, engine: AsyncEngine, ttl_s: float = 5.0) -> "FlagSource":
        async def read() -> dict[str, bool]:
            async with engine.connect() as conn:
                return await read_flags(conn)

        return cls(read, ttl_s=ttl_s)

    def stale(self, now: float) -> bool:
        return self._loaded_at is None or now - self._loaded_at >= self._ttl

    async def refresh(self) -> None:
        now = self._clock()
        if not self.stale(now):
            return
        try:
            self._flags = await self._read()
        except Exception as exc:  # noqa: BLE001 - keep last known values, never fail the job
            log.warning("feature flag refresh failed: %s", type(exc).__name__)
        self._loaded_at = now

    def enabled(self, key: str) -> bool:
        return self._flags.get(key, True)
