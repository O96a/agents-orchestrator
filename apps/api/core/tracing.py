"""
core/tracing.py — Request trace-ID middleware.
Issue #29: Request Tracing with Distributed Trace IDs

Injects a unique ``X-Request-ID`` header into every request/response so that
log lines, error reports, and downstream service calls can all be correlated.

Strategy
--------
* If the client sends ``X-Request-ID``, that value is forwarded as-is (after
  basic validation to prevent header injection).
* Otherwise, a new UUID4 trace ID is generated for each request.
* The ID is stored in a ``ContextVar`` so it can be added to structured log
  records without threading issues.
"""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

logger = logging.getLogger(__name__)

# Module-level ContextVar so any coroutine in the same task can read the ID.
_trace_id: ContextVar[str] = ContextVar("trace_id", default="")

_MAX_TRACE_ID_LEN = 64


def get_trace_id() -> str:
    """Return the trace ID for the current request context (empty string if not set)."""
    return _trace_id.get()


class TraceIDMiddleware(BaseHTTPMiddleware):
    """
    Middleware that assigns a request-scoped trace ID and appends it to every
    response as ``X-Request-ID``.
    """

    async def dispatch(self, request: Request, call_next):
        # Accept a caller-supplied ID; validate to avoid header injection
        incoming = request.headers.get("x-request-id", "")
        if incoming and len(incoming) <= _MAX_TRACE_ID_LEN and incoming.replace("-", "").isalnum():
            trace_id = incoming
        else:
            trace_id = str(uuid.uuid4())

        token = _trace_id.set(trace_id)
        try:
            response = await call_next(request)
        finally:
            _trace_id.reset(token)

        response.headers["X-Request-ID"] = trace_id
        return response
