"""
core/redis_client.py — Async Redis singleton with pub/sub helper, connection pool.
Task 1.6
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

import redis.asyncio as aioredis
from redis.asyncio.client import PubSub

from core.config import settings

_redis: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    """Return the singleton Redis connection, creating it if needed."""
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            max_connections=50,
        )
    return _redis


async def close_redis() -> None:
    """Close the Redis connection pool on shutdown."""
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


@asynccontextmanager
async def pubsub_context() -> AsyncGenerator[PubSub, None]:
    """Context manager that yields a PubSub instance and cleans up after."""
    redis = await get_redis()
    ps = redis.pubsub()
    try:
        yield ps
    finally:
        await ps.close()


async def publish(channel: str, message: str) -> None:
    """Publish a message to a Redis channel."""
    redis = await get_redis()
    await redis.publish(channel, message)


async def ping() -> bool:
    """Return True if Redis is reachable."""
    try:
        redis = await get_redis()
        return await redis.ping()
    except Exception:
        return False
