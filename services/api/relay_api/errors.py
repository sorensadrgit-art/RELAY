"""Uniform error envelope {code, message, requestId, details} for every failure."""

from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from relay_api.schemas import ErrorResponse
from relay_api.sensitive import SensitiveContent


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = dict(details or {})
        self.headers = dict(headers or {})


MAX_BODY_BYTES = 65_536  # the longest valid request is about half of that


class BodyLimit:
    """Refuse a large JSON body while it arrives: FastAPI reads the whole body into memory before
    it checks the token. Uploads have their own cap and check the token first."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].rstrip("/") == "/v1/contexts":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"0")
        size = 0

        async def capped() -> Message:
            nonlocal size
            if length.isdigit() and int(length) > MAX_BODY_BYTES:
                raise HTTPException(413, "The request is too large")
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY_BYTES:
                raise HTTPException(413, "The request is too large")
            return message

        await self.app(scope, capped, send)


def _render(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: dict[str, Any],
    headers: dict[str, str],
) -> JSONResponse:
    body = ErrorResponse(
        code=code,
        message=message,
        requestId=getattr(request.state, "request_id", ""),
        details=details,
    )
    return JSONResponse(status_code=status, content=body.model_dump(), headers=headers)


def unexpected(request: Request) -> JSONResponse:
    return _render(request, 500, "INTERNAL_ERROR", "Something went wrong on our side", {}, {})


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _render(request, exc.status, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        kinds = sorted(
            {
                k
                for e in exc.errors()
                if isinstance(err := e.get("ctx", {}).get("error"), SensitiveContent)
                for k in err.kinds
            }
        )
        if kinds:  # the value stays out of the response and the logs
            return _render(
                request,
                422,
                "SENSITIVE_CONTENT",
                "Remove passwords, keys, card or ID numbers from the request",
                {"kinds": kinds},
                {},
            )
        errors = [
            {"loc": list(e.get("loc", ())), "type": e.get("type"), "msg": e.get("msg")}
            for e in exc.errors()
        ]
        return _render(
            request, 422, "VALIDATION_ERROR", "Request is invalid", {"errors": errors}, {}
        )

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException) -> JSONResponse:
        codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 413: "BODY_TOO_LARGE"}
        code = codes.get(exc.status_code, "HTTP_ERROR")
        return _render(request, exc.status_code, code, str(exc.detail), {}, dict(exc.headers or {}))
