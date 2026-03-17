"""
core/security_headers.py — HSTS, X-Frame-Options, X-Content-Type-Options middleware.
Phase 12, Task 12.9
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Add HTTP security response headers to every response.

    * ``Strict-Transport-Security`` — only when ``production=True`` (avoids
      breaking HTTP-only dev environments).
    * ``X-Content-Type-Options: nosniff``
    * ``X-Frame-Options: DENY``
    * ``X-XSS-Protection: 1; mode=block``
    * ``Referrer-Policy: strict-origin-when-cross-origin``
    * ``Permissions-Policy`` — disable risky browser features
    * ``Cache-Control: no-store`` on /api/* paths to prevent caching auth data
    """

    def __init__(
        self,
        app,
        production: bool = False,
        hsts_max_age: int = 31_536_000,  # 1 year
    ) -> None:
        super().__init__(app)
        self.production = production
        self.hsts_max_age = hsts_max_age

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)

        # Always-on security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        # Content-Security-Policy — tightened in production
        if self.production:
            csp = (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https:; "
                "font-src 'self'; "
                "connect-src 'self' wss:; "
                "frame-ancestors 'none'; "
                "base-uri 'self'; "
                "form-action 'self';"
            )
        else:
            # Relaxed for dev (Next.js HMR, inline scripts, etc.)
            csp = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https: blob:; "
                "font-src 'self' data:; "
                "connect-src 'self' ws: wss: http: https:; "
                "frame-ancestors 'none';"
            )
        response.headers["Content-Security-Policy"] = csp

        # HSTS — only safe in production behind TLS termination
        if self.production:
            response.headers["Strict-Transport-Security"] = (
                f"max-age={self.hsts_max_age}; includeSubDomains; preload"
            )

        # Allow short-lived caching on safe read-only GET requests;
        # mutating methods and auth paths stay uncacheable.
        path = request.url.path
        _CACHEABLE_PREFIXES = ("/agents", "/pipelines", "/server/capacity", "/server/resources", "/templates")
        if (
            request.method == "GET"
            and path.startswith(_CACHEABLE_PREFIXES)
        ):
            response.headers.setdefault("Cache-Control", "private, max-age=5")
        elif not path.startswith(("/docs", "/redoc", "/openapi")):
            response.headers.setdefault(
                "Cache-Control", "no-store, no-cache, must-revalidate"
            )

        return response
