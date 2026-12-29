"""Errors that a client can understand, as problem documents (RFC 9457)."""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException

log = structlog.get_logger()


class AppError(Exception):
    """Base class. ``code`` is stable for programs, ``detail`` is for people."""

    status = 400
    code = "bad_request"

    def __init__(self, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.detail = detail
        self.extra = extra


class NotFound(AppError):
    status = 404
    code = "not_found"


class Unauthorized(AppError):
    status = 401
    code = "unauthorized"


class Forbidden(AppError):
    status = 403
    code = "forbidden"


class Conflict(AppError):
    status = 409
    code = "conflict"


class Unprocessable(AppError):
    status = 422
    code = "unprocessable"


class LimitReached(AppError):
    status = 429
    code = "limit_reached"


class ServiceUnavailable(AppError):
    status = 503
    code = "service_unavailable"


def problem(status: int, code: str, detail: str, **extra: Any) -> JSONResponse:
    body = {"type": f"/problems/{code}", "title": code.replace("_", " "), "status": status, "detail": detail}
    return JSONResponse({**body, **extra}, status_code=status, media_type="application/problem+json")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, error: AppError) -> JSONResponse:
        return problem(error.status, error.code, error.detail, **error.extra)

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, error: HTTPException) -> JSONResponse:
        return problem(error.status_code, "http_error", str(error.detail))

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        fields = [
            {"field": ".".join(str(part) for part in e["loc"][1:]), "message": e["msg"]}
            for e in error.errors()
        ]
        return problem(422, "invalid_input", "Some fields are missing or wrong.", errors=fields)

    @app.exception_handler(DataError)
    async def _refused_value(request: Request, error: DataError) -> JSONResponse:
        """PostgreSQL refuses some valid JSON, such as a zero byte in a text or a price with 20 digits."""
        log.warning("value_refused", path=request.url.path, error=type(error.orig).__name__)
        return problem(422, "invalid_input", "Some fields are missing or wrong.")

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, error: Exception) -> JSONResponse:
        log.exception("unexpected_error", path=request.url.path, error=type(error).__name__)
        return problem(500, "internal_error", "Something went wrong on our side. Please try again.")


_TEXT = {"type": "string"}
PROBLEM = {
    "title": "Problem",
    "type": "object",
    "required": ["type", "title", "status", "detail"],
    "properties": {
        "type": _TEXT,
        "title": _TEXT,
        "status": {"type": "integer"},
        "detail": _TEXT,
        "errors": {
            "type": "array",
            "items": {"type": "object", "properties": {"field": _TEXT, "message": _TEXT}},
        },
    },
}


def describe_errors(app: FastAPI) -> None:
    """Lets the API description say what a refused request really gets. FastAPI would promise a format of its own."""
    build = app.openapi

    def openapi() -> dict[str, Any]:
        if not app.openapi_schema:
            schema = build()
            for operations in schema["paths"].values():
                for operation in operations.values():
                    if refused := operation["responses"].get("422"):
                        reference = {"$ref": "#/components/schemas/Problem"}
                        refused["content"] = {"application/problem+json": {"schema": reference}}
            parts = schema["components"]["schemas"]
            for unused in ("HTTPValidationError", "ValidationError"):
                parts.pop(unused, None)
            parts["Problem"] = PROBLEM
        return app.openapi_schema or {}

    app.openapi = openapi  # type: ignore[method-assign]
