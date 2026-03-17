"""
core/middleware.py — HTTP middleware collection.

* RequestSizeLimitMiddleware — caps request body size (Issue #32)
* DrainMiddleware            — returns 503 while the server is draining (Issue #28)
"""

from __future__ import annotations

import logging

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

_DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH"})

# Paths that must remain reachable even while draining
_DRAIN_EXEMPT = frozenset({"/health", "/metrics"})


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """
    Reject requests whose ``Content-Length`` header exceeds ``max_body_bytes``.

    Note: Only ``Content-Length``-declared sizes are checked here (fast path).
    Chunked transfer-encoded requests are not rejected at this layer — Uvicorn's
    own limit (``--limit-max-requests``) handles those at the transport level.
    """

    def __init__(self, app, max_body_bytes: int = _DEFAULT_MAX_BYTES) -> None:
        super().__init__(app)
        self.max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next):
        if request.method in _WRITE_METHODS:
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    size = int(content_length)
                except ValueError:
                    return JSONResponse(
                        status_code=400,
                        content={"error": "Invalid Content-Length header"},
                    )
                if size > self.max_body_bytes:
                    limit_mb = self.max_body_bytes / (1024 * 1024)
                    logger.warning(
                        "Request body too large: %d bytes (limit %d bytes) path=%s",
                        size,
                        self.max_body_bytes,
                        request.url.path,
                    )
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": "Request body too large",
                            "limit_mb": limit_mb,
                            "received_bytes": size,
                        },
                    )
        return await call_next(request)


class DrainMiddleware(BaseHTTPMiddleware):
    """
    Return ``503 Service Unavailable`` for all new incoming requests while
    the server is performing a graceful-shutdown drain.

    */health* and */metrics* are exempted so load-balancer health probes
    can observe the draining state and stop routing traffic.

    Issue #28: Graceful Shutdown with Drain Mode
    """

    async def dispatch(self, request: Request, call_next):
        from core.shutdown import is_shutting_down  # lazy to avoid circular

        if is_shutting_down() and request.url.path not in _DRAIN_EXEMPT:
            logger.debug("Draining: rejected request to %s", request.url.path)
            return JSONResponse(
                status_code=503,
                content={"error": "Server is draining, please retry shortly"},
                headers={"Retry-After": "10"},
            )
        return await call_next(request)
