"""
services/task_queue.py — Redis Streams-based task queue with rate limiting and DLQ.

Phase 7, Tasks 7.1 · 7.5 · 7.8

Architecture
------------
* One Redis Stream per agent role: ``tasks:stream:{role}``
  Producers (pipeline_engine) XADD tasks; consumers (agent_worker) XREADGROUP.
* Single consumer group ``workers`` on every role stream.
* Dead Letter Queue: ``tasks:dlq`` stream. Tasks that exhaust max_attempts land here.
* Rate limiter: per-agent token-bucket implemented in a Lua script for atomicity.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any

import redis.asyncio as aioredis

from core.config import settings

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

_CONSUMER_GROUP = "workers"

# Lua token-bucket script (atomic): returns 1 if request allowed, 0 if denied.
_RATE_LIMIT_LUA = """
local key       = KEYS[1]
local capacity  = tonumber(ARGV[1])
local rate      = tonumber(ARGV[2])
local now       = tonumber(ARGV[3])
local cost      = tonumber(ARGV[4])

local bucket    = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens    = tonumber(bucket[1])
local last      = tonumber(bucket[2])

if tokens == nil then
    tokens = capacity
    last   = now
end

local elapsed   = math.max(0, now - last)
local refilled  = math.min(capacity, tokens + elapsed * rate)

if refilled < cost then
    redis.call('HMSET', key, 'tokens', refilled, 'last_refill', now)
    redis.call('EXPIRE', key, 120)
    return 0
end

redis.call('HMSET', key, 'tokens', refilled - cost, 'last_refill', now)
redis.call('EXPIRE', key, 120)
return 1
"""


# ── Stream name helpers ───────────────────────────────────────────────────────


def _stream_name(role: str) -> str:
    """Return the Redis Stream key for a given agent role."""
    return f"{settings.redis_task_stream}:{role}"


def _rate_key(agent_id: str | uuid.UUID) -> str:
    return f"rate:{agent_id}"


# ── Consumer group bootstrap ──────────────────────────────────────────────────


async def ensure_consumer_group(redis: aioredis.Redis, role: str) -> None:
    """
    Create the consumer group on the role stream if it doesn't already exist.
    MKSTREAM creates the stream if it is absent.
    Safe to call multiple times (BUSYGROUP error is silently ignored).
    """
    stream = _stream_name(role)
    try:
        await redis.xgroup_create(stream, _CONSUMER_GROUP, id="0", mkstream=True)
        logger.debug("Consumer group '%s' created on stream '%s'", _CONSUMER_GROUP, stream)
    except aioredis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


# ── Producer ──────────────────────────────────────────────────────────────────


async def enqueue_task(
    redis: aioredis.Redis,
    *,
    task_id: str | uuid.UUID,
    role: str,
    pipeline_id: str | uuid.UUID,
    prompt: str,
    priority: int = 0,
    max_attempts: int = 3,
) -> str:
    """
    XADD a task to the role stream.
    Returns the Redis Stream message ID (e.g. ``1681234567890-0``).
    """
    await ensure_consumer_group(redis, role)
    stream = _stream_name(role)
    fields: dict[str, str] = {
        "task_id": str(task_id),
        "pipeline_id": str(pipeline_id),
        "role": role,
        "prompt": prompt,
        "priority": str(priority),
        "max_attempts": str(max_attempts),
        "attempts": "0",
        "enqueued_at": str(time.time()),
    }
    msg_id: str = await redis.xadd(stream, fields)  # type: ignore[assignment]
    logger.info("Enqueued task %s (role=%s) → %s", task_id, role, msg_id)
    return msg_id


# ── Consumer ──────────────────────────────────────────────────────────────────


async def claim_next_task(
    redis: aioredis.Redis,
    *,
    agent_id: str | uuid.UUID,
    role: str,
    block_ms: int = 5_000,
) -> tuple[str, dict[str, str]] | None:
    """
    XREADGROUP to claim the next pending task for *role*.

    Returns ``(message_id, fields)`` or ``None`` if the block timeout expires
    without a new message.
    """
    stream = _stream_name(role)
    await ensure_consumer_group(redis, role)

    result: Any = await redis.xreadgroup(
        groupname=_CONSUMER_GROUP,
        consumername=str(agent_id),
        streams={stream: ">"},
        count=1,
        block=block_ms,
    )

    if not result:
        return None

    # result → [(stream_name, [(msg_id, {fields})])]
    messages: list[tuple[str, dict[str, str]]] = result[0][1]
    if not messages:
        return None

    msg_id, fields = messages[0]
    logger.debug("Agent %s claimed task %s from %s", agent_id, fields.get("task_id"), stream)
    return msg_id, fields


async def reclaim_pending_tasks(
    redis: aioredis.Redis,
    *,
    role: str,
    agent_id: str | uuid.UUID,
    min_idle_ms: int = 60_000,
    count: int = 10,
) -> list[tuple[str, dict[str, str]]]:
    """
    XAUTOCLAIM unacknowledged messages idle for > *min_idle_ms*.
    Useful for recovering tasks after a worker restart.
    """
    stream = _stream_name(role)
    try:
        result = await redis.xautoclaim(
            stream,
            _CONSUMER_GROUP,
            str(agent_id),
            min_idle_time=min_idle_ms,
            start_id="0-0",
            count=count,
        )
        # xautoclaim returns (next_start_id, messages, deleted_ids)
        messages = result[1] if isinstance(result, (list, tuple)) and len(result) > 1 else []
        return [(msg_id, fields) for msg_id, fields in messages]
    except Exception as exc:
        logger.warning("XAUTOCLAIM failed for role=%s: %s", role, exc)
        return []


# ── Acknowledge / Fail ────────────────────────────────────────────────────────


async def ack_task(redis: aioredis.Redis, *, role: str, message_id: str) -> None:
    """XACK — mark a message as successfully processed."""
    await redis.xack(_stream_name(role), _CONSUMER_GROUP, message_id)
    logger.debug("ACKed message %s from role=%s", message_id, role)


async def fail_task(
    redis: aioredis.Redis,
    *,
    role: str,
    message_id: str,
    fields: dict[str, str],
    error: str,
) -> bool:
    """
    Handle a task failure.

    * Increments the attempt counter.
    * If ``attempts >= max_attempts`` → ACK and send to DLQ; returns ``True``.
    * Otherwise   → ACK and re-enqueue for retry; returns ``False``.
    """
    attempts = int(fields.get("attempts", "0")) + 1
    max_attempts = int(fields.get("max_attempts", "3"))

    # Always ACK so the message leaves the PEL (pending-entries list)
    await ack_task(redis, role=role, message_id=message_id)

    if attempts >= max_attempts:
        await send_to_dlq(redis, fields=fields, error=error, attempts=attempts)
        logger.warning(
            "Task %s exhausted %d attempts → DLQ", fields.get("task_id"), max_attempts
        )
        return True  # dead-lettered

    # Re-enqueue for retry with incremented attempt count
    updated = {**fields, "attempts": str(attempts), "last_error": error}
    await redis.xadd(_stream_name(role), updated)
    logger.info(
        "Re-enqueued task %s (attempt %d/%d)", fields.get("task_id"), attempts, max_attempts
    )
    return False


# ── Dead Letter Queue (Task 7.8) ──────────────────────────────────────────────


async def send_to_dlq(
    redis: aioredis.Redis,
    *,
    fields: dict[str, str],
    error: str,
    attempts: int,
) -> str:
    """XADD the failed task to the dead letter queue stream."""
    dlq_fields: dict[str, str] = {
        **fields,
        "error": error,
        "final_attempts": str(attempts),
        "dlq_at": str(time.time()),
    }
    msg_id: str = await redis.xadd(settings.redis_dlq_stream, dlq_fields)  # type: ignore[assignment]
    logger.error(
        "Task %s → DLQ (stream=%s, msg=%s)", fields.get("task_id"), settings.redis_dlq_stream, msg_id
    )
    return msg_id


async def list_dlq_tasks(redis: aioredis.Redis, count: int = 100) -> list[dict[str, Any]]:
    """Read up to *count* entries from the dead letter queue (newest last)."""
    entries = await redis.xrange(settings.redis_dlq_stream, count=count)
    return [{"msg_id": msg_id, **fields} for msg_id, fields in entries]


async def purge_dlq(redis: aioredis.Redis) -> int:
    """Delete all entries in the DLQ stream. Returns entries removed."""
    length: int = await redis.xlen(settings.redis_dlq_stream)
    if length:
        await redis.delete(settings.redis_dlq_stream)
    return length


# ── Rate Limiter — token-bucket (Task 7.5) ────────────────────────────────────


async def check_rate_limit(
    redis: aioredis.Redis,
    *,
    agent_id: str | uuid.UUID,
    rpm: int | None = None,
    cost: int = 1,
) -> bool:
    """
    Token-bucket rate limiter for a single agent.

    * ``rpm`` — requests per minute (bucket capacity and 1-minute refill rate).
      Falls back to ``settings.agent_rate_limit_rpm`` when *None*.
    * ``cost`` — tokens consumed per call (default 1).
    * Returns ``True`` if the request is within the limit, ``False`` if throttled.
    """
    effective_rpm = max(1, rpm if rpm is not None else settings.agent_rate_limit_rpm)
    capacity = effective_rpm
    rate = effective_rpm / 60.0  # tokens per second

    key = _rate_key(agent_id)
    now = time.time()

    result: int = await redis.eval(  # type: ignore[assignment]
        _RATE_LIMIT_LUA,
        1,  # number of KEYS
        key,
        str(capacity),
        str(rate),
        str(now),
        str(cost),
    )
    allowed = bool(result)
    if not allowed:
        logger.debug("Rate-limit hit for agent %s (rpm=%d)", agent_id, effective_rpm)
    return allowed


# ── Queue management helpers ──────────────────────────────────────────────────


async def queue_depth(redis: aioredis.Redis, role: str) -> int:
    """Return the number of messages in the role stream (all, including acknowledged)."""
    try:
        info = await redis.xinfo_stream(_stream_name(role))
        # XINFO STREAM returns a flat list [key, value, ...]
        if isinstance(info, dict):
            return int(info.get("length", 0))
        # older redis-py returns pairs
        it = iter(info)
        info_dict = dict(zip(it, it))
        return int(info_dict.get(b"length", info_dict.get("length", 0)))
    except aioredis.ResponseError:
        return 0


async def pending_count(redis: aioredis.Redis, role: str) -> int:
    """Return number of unacknowledged (in-flight) messages for the consumer group."""
    try:
        info = await redis.xpending(
            _stream_name(role), _CONSUMER_GROUP
        )
        # xpending returns (count, min_id, max_id, consumers)
        if isinstance(info, (list, tuple)):
            return int(info[0]) if info else 0
        return 0
    except aioredis.ResponseError:
        return 0


# ── Priority aging / boost (Issue #43) ───────────────────────────────────────


async def boost_stale_tasks(
    age_minutes: int = 30,
    boost_amount: int = 1,
) -> int:
    """Boost the priority of pending tasks that have been waiting too long.

    Tasks waiting longer than ``age_minutes`` have their priority decreased
    (lower number = higher priority) by ``boost_amount``, clamped to 1.

    Returns the number of tasks boosted.
    """
    from datetime import datetime, timedelta, timezone

    from core.database import AsyncSessionLocal
    from models.task import Task
    from sqlalchemy import select, update

    cutoff = datetime.now(timezone.utc) - timedelta(minutes=age_minutes)
    try:
        async with AsyncSessionLocal() as db:
            # Find pending tasks older than cutoff that aren't already at max priority
            result = await db.execute(
                select(Task).where(
                    Task.status == "pending",
                    Task.created_at <= cutoff,
                    Task.priority > 1,
                )
            )
            stale = result.scalars().all()
            if not stale:
                return 0
            for task in stale:
                task.priority = max(1, task.priority - boost_amount)
            await db.commit()
            if stale:
                logger.info(
                    "Priority aging: boosted %d stale pending tasks (cutoff=%s)",
                    len(stale),
                    cutoff.isoformat(),
                )
            return len(stale)
    except Exception as exc:
        logger.error("boost_stale_tasks failed: %s", exc)
        return 0

