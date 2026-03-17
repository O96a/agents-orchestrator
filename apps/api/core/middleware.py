"""
core/middleware.py — HTTP middleware collection.

* RequestSizeLimitMiddleware — caps request body size (Issue #32)
* DrainMiddleware            — returns 503 while the server is draining (Issue #28)
* AuditMiddleware            — auto-logs mutating API calls (Issue #9)
"""

from __future__ import annotations

import logging
import re

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

_DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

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


# ── Path → (resource_type, action) heuristic ─────────────────────────────────

# Patterns ordered from most to least specific
_AUDIT_PATTERNS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"^/agents/[^/]+/stop$"),        "agent",    "stop"),
    (re.compile(r"^/agents/[^/]+/pause$"),        "agent",    "pause"),
    (re.compile(r"^/agents/[^/]+/resume$"),       "agent",    "resume"),
    (re.compile(r"^/agents/[^/]+/clone$"),        "agent",    "clone"),
    (re.compile(r"^/agents/[^/]+$"),              "agent",    "update"),
    (re.compile(r"^/agents$"),                    "agent",    "spawn"),
    (re.compile(r"^/pipelines/[^/]+$"),           "pipeline", "update"),
    (re.compile(r"^/pipelines$"),                 "pipeline", "create"),
    (re.compile(r"^/templates/[^/]+$"),           "template", "update"),
    (re.compile(r"^/templates$"),                 "template", "create"),
    (re.compile(r"^/users/[^/]+$"),               "user",     "update"),
    (re.compile(r"^/users$"),                     "user",     "create"),
    (re.compile(r"^/settings$"),                  "setting",  "update"),
    (re.compile(r"^/auth/login$"),                "session",  "login"),
    (re.compile(r"^/plugins/[^/]+/execute$"),     "plugin",   "execute"),
]

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I
)

_AUDIT_SKIP_PATHS = frozenset({"/health", "/metrics", "/audit"})


def _infer_audit_meta(method: str, path: str) -> tuple[str, str | None]:
    """Return (action, resource_type) for a request, or ('', None) to skip."""
    if method == "DELETE":
        # Infer resource_type from first path segment
        parts = [p for p in path.split("/") if p]
        rtype = parts[0].rstrip("s") if parts else None  # naive singularise
        return "delete", rtype

    for pattern, rtype, action in _AUDIT_PATTERNS:
        if pattern.match(path):
            return action, rtype
    return "", None


class AuditMiddleware(BaseHTTPMiddleware):
    """
    Automatically write one AuditLog record for every state-mutating API
    call (POST / PUT / PATCH / DELETE) that returns a 2xx status code.

    The middleware is best-effort: if Redis / DB is unavailable the audit
    write is silently skipped — it must never break the primary request.

    Issue #9: Audit Log & Activity Timeline
    """

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)

        method = request.method
        if method not in _WRITE_METHODS:
            return response

        path = request.url.path
        # Skip audit infrastructure paths and non-2xx responses
        if any(path.startswith(p) for p in _AUDIT_SKIP_PATHS):
            return response
        if not (200 <= response.status_code < 300):
            return response

        action, resource_type = _infer_audit_meta(method, path)
        if not action:
            return response

        # Extract user_id from JWT (best-effort, no DB hit here)
        user_id: str | None = None
        try:
            from core.security import decode_access_token
            auth_header = request.headers.get("authorization", "")
            if auth_header.startswith("Bearer "):
                payload = decode_access_token(auth_header[7:])
                user_id = payload.get("sub")
        except Exception:
            pass

        # Extract resource_id from URL
        resource_id: str | None = None
        match = _UUID_RE.search(path)
        if match:
            resource_id = match.group(0)

        request_id = request.headers.get("x-request-id")
        ip_address = request.client.host if request.client else None
        user_agent = request.headers.get("user-agent")

        # Fire-and-forget audit write using a background task
        import asyncio

        async def _write():
            try:
                from core.database import AsyncSessionLocal
                from services.audit_service import log_event
                async with AsyncSessionLocal() as db:
                    await log_event(
                        db,
                        action=action,
                        user_id=user_id,
                        actor_type="user" if user_id else "system",
                        resource_type=resource_type,
                        resource_id=resource_id,
                        details={"method": method, "path": path, "status": response.status_code},
                        ip_address=ip_address,
                        user_agent=user_agent,
                        request_id=request_id,
                    )
            except Exception as exc:
                logger.debug("AuditMiddleware write failed: %s", exc)

        asyncio.ensure_future(_write())
        return response

