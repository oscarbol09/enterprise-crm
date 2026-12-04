"""
Structured API Exception Taxonomy & Global Error Handlers.
Ensures every HTTP, validation, rate-limit, and domain error returns a stable
machine-readable `error_code` alongside the human-readable `detail`.
"""

from collections.abc import Mapping
from typing import Any

import structlog
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = structlog.get_logger(__name__)

_DEFAULT_ERROR_CODES: dict[int, str] = {
    status.HTTP_400_BAD_REQUEST: "BAD_REQUEST",
    status.HTTP_401_UNAUTHORIZED: "UNAUTHORIZED",
    status.HTTP_403_FORBIDDEN: "RBAC_FORBIDDEN",
    status.HTTP_404_NOT_FOUND: "RESOURCE_NOT_FOUND",
    status.HTTP_409_CONFLICT: "CONFLICT",
    status.HTTP_422_UNPROCESSABLE_CONTENT: "UNPROCESSABLE_ENTITY",
    status.HTTP_429_TOO_MANY_REQUESTS: "RATE_LIMIT_EXCEEDED",
    status.HTTP_502_BAD_GATEWAY: "UPSTREAM_PROVIDER_ERROR",
    status.HTTP_503_SERVICE_UNAVAILABLE: "SERVICE_UNAVAILABLE",
}


class AppHTTPException(HTTPException):
    """HTTPException carrying a stable, i18n-friendly `error_code`."""

    def __init__(
        self,
        status_code: int,
        detail: Any,
        *,
        error_code: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.error_code = error_code


def resolve_error_code(
    status_code: int,
    headers: Mapping[str, str] | None = None,
    explicit_code: str | None = None,
) -> str:
    if explicit_code:
        return explicit_code
    if headers and any(k.lower() == "x-stage-gate-fields" for k in headers):
        return "STAGE_GATE_REQUIRED"
    return _DEFAULT_ERROR_CODES.get(status_code, f"HTTP_{status_code}")


def register_exception_handlers(app: FastAPI) -> None:
    """Attaches unified JSON error handlers preserving headers and `detail`."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        explicit = exc.error_code if isinstance(exc, AppHTTPException) else None
        headers = dict(exc.headers) if exc.headers else None
        code = resolve_error_code(exc.status_code, headers, explicit)
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": code, "detail": exc.detail},
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error_code": "VALIDATION_ERROR",
                "detail": "Validation failed",
                "errors": jsonable_encoder(exc.errors()),
            },
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled internal server exception", path=request.url.path, error=str(exc))
        message = "An unexpected error occurred while processing your request. The incident has been logged."
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error_code": "INTERNAL_SERVER_ERROR",
                "detail": message,
                "message": message,
                "status": 500,
            },
        )
