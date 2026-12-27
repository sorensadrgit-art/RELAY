"""Worker entry point: lease -> run -> complete, forever. Offline providers only
in P0 (mock model, fixture search); browser automation stays disabled."""

import asyncio
import logging
import os
import socket
import time
from pathlib import Path

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.db import make_engine
from relay_api.domain.states import TaskState
from relay_api.domain.tasks import mark_cancelled
from relay_api.settings import Settings
from relay_api.telemetry import configure
from relay_worker.adapters.site_rules import SiteRules
from relay_worker.browser import BrowserAdapter
from relay_worker.flags import FlagSource
from relay_worker.orchestrator import Deps, run_job
from relay_worker.policy import PolicyController, UrlPolicy
from relay_worker.providers.gemini import GeminiModelProvider
from relay_worker.providers.model import MockModelProvider, ModelProvider
from relay_worker.providers.search import FixtureSearchProvider, SearchProvider
from relay_worker.providers.tavily import TavilySearchProvider
from relay_worker.queue import LeaseLost, complete, fail, lease_job, retire_crashed
from relay_worker.quota import ProviderQuota

IDLE_S = 0.5
RETRY_S = 5
AUDIT_DAYS = 90  # docs/PRIVACY.md
SWEEP_INTERVAL_S = 300  # retention sweep every 5 min, independent of queue idleness


_last_sweep = 0.0
log = logging.getLogger(__name__)


async def run_once(
    engine: AsyncEngine,
    deps: Deps,
    worker_id: str,
    lease_s: int = 30,
    sweep_interval_s: int = SWEEP_INTERVAL_S,
) -> bool:
    """Lease and run one job. Returns False when the queue was empty."""
    global _last_sweep  # noqa: PLW0603 - module-level sweep timer
    now = time.monotonic()
    if now - _last_sweep >= sweep_interval_s:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM context_artifacts WHERE expires_at <= now()"))
            for table in ("daily_task_counts", "daily_task_totals"):
                await conn.execute(
                    text(f"DELETE FROM {table} WHERE day < (now() AT TIME ZONE 'UTC')::date")  # noqa: S608
                )
            await conn.execute(
                text("DELETE FROM provider_usage WHERE period < now() - interval '62 days'")
            )
            await conn.execute(
                text("DELETE FROM audit_events WHERE at < now() - make_interval(days => :d)"),
                {"d": AUDIT_DAYS},
            )
        _last_sweep = now
    async with engine.begin() as conn:
        await retire_crashed(conn)
    async with engine.begin() as conn:
        job = await lease_job(conn, worker_id, lease_s)
    if job is None:
        return False
    try:
        try:
            await run_job(engine, job, deps, asyncio.Event())
        except Exception as exc:  # noqa: BLE001 - the job system owns retries
            log.warning("job failed task=%s error=%s", job.task_id, type(exc).__name__)
            async with engine.begin() as conn:
                await fail(
                    conn,
                    job.id,
                    job.leased_by,
                    f"{type(exc).__name__}: {exc}"[:200],
                    retry_in_s=RETRY_S,
                )
            return True
        async with engine.begin() as conn:
            # Task row first, as in cancel_task: a Stop lands either before this, and is ended
            # here, or after it, when the API sees a finished job and ends the task itself.
            task = (
                await conn.execute(
                    text("SELECT state, revision FROM tasks WHERE id = :t FOR UPDATE"),
                    {"t": job.task_id},
                )
            ).first()
            await complete(conn, job.id, job.leased_by)
            state = task.state if task else None
            if task and state == TaskState.CANCEL_REQUESTED:
                await mark_cancelled(conn, job.task_id, task.revision)
                state = TaskState.CANCELLED
        log.info("job done task=%s state=%s", job.task_id, state)
    except LeaseLost:
        pass  # another worker holds the job now and will finish or retry the task
    return True


def _model(settings: Settings, fixtures: Path, engine: AsyncEngine | None) -> ModelProvider:
    if settings.model_provider == "gemini":
        if settings.gemini_api_key is None:
            raise RuntimeError("RELAY_MODEL_PROVIDER=gemini needs RELAY_GEMINI_API_KEY")
        limit = settings.gemini_requests_per_day
        return GeminiModelProvider(
            settings.gemini_api_key.get_secret_value(),
            settings.gemini_model,
            cost_cents=settings.model_cost_cents,
            take=ProviderQuota.gemini(engine, limit).take if engine and limit else None,
        )
    return MockModelProvider(fixtures / "model")


def _search(settings: Settings, fixtures: Path, engine: AsyncEngine | None) -> SearchProvider:
    if settings.search_provider == "tavily":
        if settings.tavily_api_key is None:
            raise RuntimeError("RELAY_SEARCH_PROVIDER=tavily needs RELAY_TAVILY_API_KEY")
        limit = settings.tavily_credits_per_month
        return TavilySearchProvider(
            settings.tavily_api_key.get_secret_value(),
            take=ProviderQuota.tavily(engine, limit).take if engine and limit else None,
        )
    return FixtureSearchProvider(fixtures / "search" / "find.json")


def build_deps(settings: Settings, engine: AsyncEngine | None = None) -> Deps:
    fixtures = Path(settings.fixture_dir)
    url_policy, rules, transport = UrlPolicy(), SiteRules(), None
    if settings.fixture_web:
        if settings.environment != "test":
            raise RuntimeError("RELAY_FIXTURE_WEB replaces DNS and HTTP; fixture_web is test-only")
        page = (fixtures / "web" / "summer_soccer" / "index.html").read_bytes()

        async def fixture_dns(host: str) -> list[str]:
            return ["93.184.216.34"]  # public, so the SSRF policy still runs for real

        def serve(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, headers={"content-type": "text/html"}, content=page)

        url_policy, transport = UrlPolicy(resolver=fixture_dns), httpx.MockTransport(serve)
    return Deps(
        settings=settings,
        model=_model(settings, fixtures, engine),
        search=_search(settings, fixtures, engine),
        policy=PolicyController(
            settings, flags=FlagSource.for_engine(engine) if engine is not None else None
        ),
        url_policy=url_policy,
        transport=transport,
        rules=rules,
        browser=BrowserAdapter(settings, url_policy, rules=rules)
        if settings.browser_enabled
        else None,
    )


async def main() -> None:
    settings = Settings()
    if not settings.worker_database_url:
        raise SystemExit("RELAY_WORKER_DATABASE_URL is required")
    configure(settings, "relay-worker")
    engine = make_engine(settings.worker_database_url)
    deps = build_deps(settings, engine)
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    try:
        while True:
            if not await run_once(engine, deps, worker_id):
                await asyncio.sleep(IDLE_S)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
