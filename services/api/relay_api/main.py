import logging
import re
import traceback
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from relay_api.auth import TokenVerifier
from relay_api.db import make_engine
from relay_api.errors import BodyLimit, install_error_handlers, unexpected
from relay_api.routers import admin, contexts, health, preferences, privacy, saved, tasks, usage
from relay_api.settings import Settings
from relay_api.telemetry import annotate, configure, route, span

log = logging.getLogger("relay_api")
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    # The API description is for development; in prod it would only help someone probing.
    openapi_url = None if settings.environment == "prod" else "/openapi.json"
    app = FastAPI(title="RELAY API", version="0.1.0", openapi_url=openapi_url)
    app.state.settings = settings
    configure(settings, "relay-api")
    app.state.verifier = TokenVerifier(settings)
    app.state.engine = make_engine(settings.api_database_url) if settings.api_database_url else None
    install_error_handlers(app)
    app.add_middleware(BodyLimit)  # innermost: its refusal goes through the error handlers

    @app.middleware("http")
    async def request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        supplied = request.headers.get("x-request-id", "")
        rid = supplied if _SAFE_REQUEST_ID.match(supplied) else uuid.uuid4().hex
        request.state.request_id = rid
        with span("http.request", **{"http.route": route(request.url.path)}):
            try:
                response = await call_next(request)
            except Exception as exc:  # noqa: BLE001 - the client still gets the envelope
                # Where, but not the message: it can hold what the user typed.
                at = traceback.extract_tb(exc.__traceback__)[-1]
                where = f"{type(exc).__name__} at {Path(at.filename).name}:{at.lineno}"
                log.error("unhandled error=%s request=%s", where, rid)
                response = unexpected(request)
            annotate(**{"http.status_code": response.status_code})
        response.headers["x-request-id"] = rid
        return response

    # Added last, so outermost: an error without these headers looks like a lost connection.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.web_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Last-Event-ID"],
        expose_headers=["x-request-id"],
    )

    app.include_router(health.router)
    app.include_router(tasks.router)
    app.include_router(usage.router)
    app.include_router(contexts.router)
    app.include_router(saved.router)
    app.include_router(preferences.router)
    app.include_router(privacy.router)
    app.include_router(admin.router)
    return app
