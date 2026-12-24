import re
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from relay_api.auth import TokenVerifier
from relay_api.db import make_engine
from relay_api.errors import install_error_handlers
from relay_api.routers import admin, contexts, health, preferences, privacy, saved, tasks, usage
from relay_api.settings import Settings
from relay_api.telemetry import annotate, configure, route, span

_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="RELAY API", version="0.1.0")
    settings = settings or Settings()
    app.state.settings = settings
    configure(settings, "relay-api")
    app.state.verifier = TokenVerifier(settings)
    app.state.engine = make_engine(settings.api_database_url) if settings.api_database_url else None
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.web_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Last-Event-ID"],
        expose_headers=["x-request-id"],
    )

    @app.middleware("http")
    async def request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        supplied = request.headers.get("x-request-id", "")
        rid = supplied if _SAFE_REQUEST_ID.match(supplied) else uuid.uuid4().hex
        request.state.request_id = rid
        with span("http.request", **{"http.route": route(request.url.path)}):
            response = await call_next(request)
            annotate(**{"http.status_code": response.status_code})
        response.headers["x-request-id"] = rid
        return response

    app.include_router(health.router)
    app.include_router(tasks.router)
    app.include_router(usage.router)
    app.include_router(contexts.router)
    app.include_router(saved.router)
    app.include_router(preferences.router)
    app.include_router(privacy.router)
    app.include_router(admin.router)
    return app
