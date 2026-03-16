"""
core/rate_limiter.py — Per-IP and per-user rate-limiting middleware.
Phase 12, Task 12.4

Strategy
--------
* Fixed-window counters stored in Redis (TTL = window seconds).
* Per-IP limit:   ``RATE_LIMIT_IP_RPM`` requests / minute (default 200).
* Per-user limit: ``RATE_LIMIT_USER_RPM`` requests / minute (default 100).
  User identity extracted from the Bearer JWT sub-claim (no full validation
  overhead — just claim parsing, not signature verification).

Paths exempted from rate limiting: /health, /, /docs, /redoc, /openapi.json.
"""

from __future__ import annotations

import base64
import json
import logging

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from core.config import settings

logger = logging.getLogger(__name__)

_EXEMPT_PATHS = {"/health", "/", "/docs", "/redoc", "/openapi.json"}


def _extract_user_sub(authorization: str | None) -> str | None:
    """
    Extract the ``sub`` claim from a JWT Bearer token without full verification.
    Used only as a rate-limit key — the actual auth happens in the dependency.
    Returns None if the header is missing or the token is malformed.
    """
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization[7:]
    try:
        # JWT payload is the second segment (base64url-encoded JSON)
        payload_b64 = token.split(".")[1]
        # Re-pad to a multiple of 4
        padding = 4 - len(payload_b64) % 4
        payload_bytes = base64.urlsafe_b64decode(payload_b64 + "=" * padding)
        payload = json.loads(payload_bytes)
        return str(payload.get("sub", ""))
    except Exception:
        return None


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Redis-backed fixed-window rate limiter.

    Limits:
      * ``ip_rpm``   — per source IP (fallback when no user token provided).
      * ``user_rpm`` — per authenticated user (takes priority when JWT present).
    """

    def __init__(
        self,
        app,
        ip_rpm: int = 200,
        user_rpm: int = 100,
    ) -> None:
        super().__init__(app)
        self.ip_rpm = ip_rpm
        self.user_rpm = user_rpm

    async def dispatch(self, request: Request, call_next):
        if request.url.path in _EXEMPT_PATHS:
            return await call_next(request)

        # Determine the rate-limit key and limit
        user_sub = _extract_user_sub(request.headers.get("authorization"))
        if user_sub:
            rl_key = f"ratelimit:user:{user_sub}"
            limit = self.user_rpm
            bucket = "user"
        else:
            client_ip = (request.client.host if request.client else "unknown")
            rl_key = f"ratelimit:ip:{client_ip}"
            limit = self.ip_rpm
            bucket = "ip"

        try:
            from core.redis_client import get_redis
            redis = await get_redis()
            current = await redis.incr(rl_key)
            if current == 1:
                await redis.expire(rl_key, 60)  # 1-minute window
            if current > limit:
                logger.warning(
                    "Rate limit exceeded [%s=%s] requests=%d limit=%d",
                    bucket,
                    rl_key.split(":", 2)[-1],
                    current,
                    limit,
                )
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": "Too many requests",
                        "retry_after": 60,
                        "limit": limit,
                    },
                    headers={"Retry-After": "60", "X-RateLimit-Limit": str(limit)},
                )
        except Exception as exc:
            # Redis unavailable — allow through rather than block all traffic
            logger.debug("Rate limiter Redis error (allowing request): %s", exc)

        return await call_next(request)
