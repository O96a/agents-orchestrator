"""
core/error_handlers.py — Global FastAPI exception handlers for structured error responses.
Phase 12, Task 12.11
"""

from __future__ import annotations

import logging

from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """Structured JSON response for HTTP errors (4xx/5xx raised explicitly)."""
    if exc.status_code >= 500:
        logger.error(
            "HTTP %d on %s %s: %s",
            exc.status_code, request.method, request.url.path, exc.detail,
        )
    else:
        logger.warning(
            "HTTP %d on %s %s: %s",
            exc.status_code, request.method, request.url.path, exc.detail,
        )
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail, "status_code": exc.status_code},
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Structured JSON response for Pydantic validation failures (422)."""
    logger.warning(
        "Validation error on %s %s: %s",
        request.method, request.url.path, exc.errors(),
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "Request validation failed",
            "details": exc.errors(),
        },
    )


async def unhandled_exception_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    """
    Catch-all for unhandled exceptions.

    Logs the full traceback, optionally captures to Sentry, and returns a
    generic 500 so that stack traces are never exposed to clients.
    """
    logger.exception(
        "Unhandled exception on %s %s", request.method, request.url.path
    )

    # Optional Sentry capture — only when SDK is installed and configured
    try:
        import sentry_sdk  # type: ignore
        sentry_sdk.capture_exception(exc)
    except ImportError:
        pass

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "Internal server error"},
    )


def init_sentry(dsn: str, environment: str = "production") -> None:
    """
    Initialise the Sentry SDK if ``sentry-sdk[fastapi]`` is installed and a
    DSN is configured.  Called once at application startup.
    """
    if not dsn:
        return
    try:
        import sentry_sdk  # type: ignore
        from sentry_sdk.integrations.fastapi import FastApiIntegration  # type: ignore
        from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration  # type: ignore

        sentry_sdk.init(
            dsn=dsn,
            environment=environment,
            traces_sample_rate=0.1,
            integrations=[FastApiIntegration(), SqlalchemyIntegration()],
            send_default_pii=False,
        )
        logger.info("Sentry initialised (environment=%s)", environment)
    except ImportError:
        logger.info(
            "sentry-sdk not installed — Sentry integration skipped. "
            "Install with: pip install sentry-sdk[fastapi]"
        )
