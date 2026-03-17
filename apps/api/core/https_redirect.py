"""
core/https_redirect.py — HTTP→HTTPS redirect middleware (Issue #40).

Only active in production (``production=True``).  In non-production
environments it is a no-op so local dev over plain HTTP keeps working.

The middleware:
* Checks the ``X-Forwarded-Proto`` header first (set by Caddy / Traefik /
  cloud LBs) to decide whether the original client connection was plain HTTP.
* Falls back to the raw request scheme as a secondary signal.
* Exempts the ``/health`` endpoint so load-balancer probes are never
  redirected in a way that breaks the health check.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import RedirectResponse

_HTTPS_EXEMPT = frozenset({"/health"})


class HTTPSRedirectMiddleware(BaseHTTPMiddleware):
    """Redirect plain-HTTP requests to HTTPS (production only)."""

    def __init__(self, app, production: bool = False, status_code: int = 301) -> None:
        super().__init__(app)
        self.production = production
        self.status_code = status_code

    async def dispatch(self, request: Request, call_next):
        if not self.production:
            return await call_next(request)

        if request.url.path in _HTTPS_EXEMPT:
            return await call_next(request)

        # Respect reverse-proxy header first
        proto = request.headers.get("x-forwarded-proto", request.url.scheme)
        if proto == "http":
            https_url = request.url.replace(scheme="https")
            return RedirectResponse(url=str(https_url), status_code=self.status_code)

        return await call_next(request)
