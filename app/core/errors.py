"""One error shape for the whole API (RFC 9457 problem details).

Every error response looks like:
    {"type": "about:blank", "title": "Not found", "status": 404,
     "code": "project_not_found", "detail": "...", "request_id": "..."}

`code` is stable and meant for the client. `detail` is for people. Internal errors
never leak a stack trace or exception text to the client.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_var

logger = logging.getLogger(__name__)

PROBLEM_JSON = "application/problem+json"


class AppError(Exception):
    """Base class for expected, client facing errors."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "bad_request"
    title: str = "Bad request"

    def __init__(self, detail: str | None = None, *, code: str | None = None) -> None:
        super().__init__(detail or self.title)
        self.detail = detail or self.title
        if code:
            self.code = code


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"
    title = "Not found"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"
    title = "Conflict"


class AuthenticationError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "not_authenticated"
    title = "Not authenticated"


class PermissionDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"
    title = "Forbidden"


class UsageLimitError(AppError):
    status_code = status.HTTP_402_PAYMENT_REQUIRED
    code = "usage_limit_reached"
    title = "Monthly usage limit reached"


def problem(
    status_code: int,
    title: str,
    code: str,
    detail: str | None = None,
    extra: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status_code,
        "code": code,
        "detail": detail or title,
        "request_id": request_id_var.get(),
    }
    if extra:
        body.update(extra)
    return JSONResponse(body, status_code=status_code, media_type=PROBLEM_JSON, headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return problem(exc.status_code, exc.title, exc.code, exc.detail, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Echo field locations and messages, never the submitted values (could be passwords).
        errors = [
            {"loc": [str(p) for p in err.get("loc", ())], "msg": err.get("msg", "")}
            for err in exc.errors()
        ]
        # Logged too (locations and messages only): the UI shows one line, so a refused form was
        # otherwise impossible to trace from the server.
        logger.warning("validation_error", extra={"errors": errors})
        return problem(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Invalid request",
            "validation_error",
            "Some fields are missing or invalid.",
            extra={"errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        title = str(exc.detail) if exc.detail else "Error"
        return problem(exc.status_code, title, f"http_{exc.status_code}", title)

    @app.exception_handler(RateLimitExceeded)
    async def _rate_limited(_: Request, exc: RateLimitExceeded) -> JSONResponse:
        return problem(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests",
            "rate_limited",
            "Too many attempts. Wait a minute and try again.",
            headers={"Retry-After": "60"},
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error", extra={"error_type": type(exc).__name__})
        return problem(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Internal error",
            "internal_error",
            "Something went wrong on our side. Try again in a moment.",
        )
