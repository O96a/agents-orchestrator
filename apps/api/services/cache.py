"""
services/cache.py — Redis-backed generic cache with TTL, Prometheus metrics,
and pattern-based invalidation.

Issue #26: Caching Layer for Templates and Static Data
"""

from __future__ import annotations

import json
import logging
from typing import Any

from prometheus_client import Counter, Histogram

from core.redis_client import get_redis

logger = logging.getLogger(__name__)

# ── Prometheus metrics ────────────────────────────────────────────────────────

_cache_hits = Counter(
    "agentic_lab_cache_hits_total",
    "Total cache hits",
    ["key_prefix"],
)
_cache_misses = Counter(
    "agentic_lab_cache_misses_total",
    "Total cache misses",
    ["key_prefix"],
)
_cache_latency = Histogram(
    "agentic_lab_cache_latency_seconds",
    "Cache operation latency in seconds",
    ["operation"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0),
)

# ── TTL constants (seconds) ───────────────────────────────────────────────────

TEMPLATE_TTL = 300       # 5 minutes
SETTINGS_TTL = 60        # 1 minute
CAPACITY_TTL = 30        # 30 seconds
DEFAULT_TTL = 300        # 5 minutes


def _key_prefix(key: str) -> str:
    """Extract the namespace prefix from a colon-delimited key."""
    return key.split(":")[0] if ":" in key else key


class CacheService:
    """
    Thin async Redis cache wrapper.

    Keys should follow ``namespace:identifier``, e.g.
    ``template:researcher``, ``settings:global``, ``capacity:current``.

    All keys are namespaced under the ``cache:`` Redis prefix to avoid
    collisions with other Redis data (streams, pub/sub, etc.).
    """

    _PREFIX = "cache:"

    def _full_key(self, key: str) -> str:
        return f"{self._PREFIX}{key}"

    async def get(self, key: str) -> Any | None:
        """Return the cached value or *None* on miss / error."""
        prefix = _key_prefix(key)
        try:
            with _cache_latency.labels("get").time():
                redis = await get_redis()
                raw = await redis.get(self._full_key(key))
            if raw is None:
                _cache_misses.labels(prefix).inc()
                return None
            _cache_hits.labels(prefix).inc()
            return json.loads(raw)
        except Exception as exc:
            logger.debug("Cache GET error key=%s: %s", key, exc)
            _cache_misses.labels(prefix).inc()
            return None

    async def set(self, key: str, value: Any, ttl: int = DEFAULT_TTL) -> None:
        """Serialise *value* to JSON and store it with the given *ttl*."""
        try:
            with _cache_latency.labels("set").time():
                redis = await get_redis()
                await redis.set(
                    self._full_key(key),
                    json.dumps(value, default=str),
                    ex=ttl,
                )
        except Exception as exc:
            logger.debug("Cache SET error key=%s: %s", key, exc)

    async def delete(self, key: str) -> None:
        """Delete a single cache key."""
        try:
            redis = await get_redis()
            await redis.delete(self._full_key(key))
        except Exception as exc:
            logger.debug("Cache DELETE error key=%s: %s", key, exc)

    async def delete_pattern(self, pattern: str) -> int:
        """
        Delete all cache keys matching a glob *pattern*.

        Returns the number of keys deleted.
        Example: ``await cache.delete_pattern("template:*")``
        """
        try:
            redis = await get_redis()
            keys = [k async for k in redis.scan_iter(f"{self._PREFIX}{pattern}")]
            if keys:
                return await redis.delete(*keys)
            return 0
        except Exception as exc:
            logger.debug("Cache DELETE_PATTERN error pattern=%s: %s", pattern, exc)
            return 0

    async def exists(self, key: str) -> bool:
        """Return *True* if the key exists in the cache."""
        try:
            redis = await get_redis()
            return bool(await redis.exists(self._full_key(key)))
        except Exception:
            return False

    async def ttl(self, key: str) -> int:
        """Return remaining TTL in seconds, or -2 if key does not exist."""
        try:
            redis = await get_redis()
            return await redis.ttl(self._full_key(key))
        except Exception:
            return -2


# ── Module-level singleton ────────────────────────────────────────────────────

cache = CacheService()
