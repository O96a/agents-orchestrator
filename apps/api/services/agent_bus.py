"""
services/agent_bus.py — Inter-agent messaging and agent-to-orchestrator status reporting.

Phase 7, Tasks 7.6 · 7.7

Channels
--------
* ``agent:msg:{agent_id}``           — point-to-point pub/sub for collaborative agents.
* ``agent:status``                   — broadcast channel for agent lifecycle events
                                       (task_started | task_progress | task_completed | task_failed).

All payloads are JSON-encoded.  Subscribers receive raw JSON strings and are
responsible for parsing them.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any, AsyncGenerator

import redis.asyncio as aioredis

from core.config import settings

logger = logging.getLogger(__name__)

# ── Channel helpers ───────────────────────────────────────────────────────────


def agent_msg_channel(agent_id: str | uuid.UUID) -> str:
    """Redis pub/sub channel for messages directed at a specific agent."""
    return f"agent:msg:{agent_id}"


def agent_status_channel() -> str:
    """Shared channel for agent-to-orchestrator status events."""
    return settings.redis_agent_status_channel


# ── Inter-agent messaging (Task 7.6) ─────────────────────────────────────────


async def publish_agent_message(
    redis: aioredis.Redis,
    *,
    sender_id: str | uuid.UUID,
    target_id: str | uuid.UUID,
    content: str,
    message_type: str = "text",
    metadata: dict[str, Any] | None = None,
) -> int:
    """
    Publish a message from *sender_id* to *target_id* via Redis pub/sub.

    Only meaningful when both agents are on the collaborative network
    (``mode == "collaborative"``).  Returns the number of subscribers that
    received the message.
    """
    payload = json.dumps(
        {
            "type": message_type,
            "sender_id": str(sender_id),
            "target_id": str(target_id),
            "content": content,
            "metadata": metadata or {},
            "ts": time.time(),
        }
    )
    channel = agent_msg_channel(target_id)
    receivers: int = await redis.publish(channel, payload)
    logger.debug(
        "Agent %s → agent %s (%s, %d subscriber(s))",
        sender_id,
        target_id,
        message_type,
        receivers,
    )
    return receivers


async def subscribe_agent_messages(
    redis: aioredis.Redis,
    agent_id: str | uuid.UUID,
) -> AsyncGenerator[dict[str, Any], None]:
    """
    Async generator yielding decoded message dicts received on this agent's channel.

    Usage::

        async for msg in subscribe_agent_messages(redis, agent_id):
            handle(msg)

    The generator runs until the caller breaks or the pub/sub connection closes.
    """
    channel = agent_msg_channel(agent_id)
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel)
    logger.debug("Agent %s subscribed to %s", agent_id, channel)
    try:
        async for raw in pubsub.listen():
            if raw["type"] != "message":
                continue
            try:
                yield json.loads(raw["data"])
            except json.JSONDecodeError:
                logger.warning("Unparseable message on %s: %s", channel, raw["data"])
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()


# ── Agent-to-orchestrator reporting (Task 7.7) ───────────────────────────────


async def report_task_event(
    redis: aioredis.Redis,
    *,
    agent_id: str | uuid.UUID,
    task_id: str | uuid.UUID,
    pipeline_id: str | uuid.UUID,
    event_type: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """
    Publish a task lifecycle event to the shared orchestrator event channel.

    *event_type* should be one of:
      ``task_started`` | ``task_progress`` | ``task_completed`` | ``task_failed``
    """
    payload = json.dumps(
        {
            "type": event_type,
            "agent_id": str(agent_id),
            "task_id": str(task_id),
            "pipeline_id": str(pipeline_id),
            "detail": detail or {},
            "ts": time.time(),
        }
    )
    await redis.publish(agent_status_channel(), payload)
    logger.debug(
        "Agent %s reported %s for task %s", agent_id, event_type, task_id
    )


async def report_task_started(
    redis: aioredis.Redis,
    *,
    agent_id: str | uuid.UUID,
    task_id: str | uuid.UUID,
    pipeline_id: str | uuid.UUID,
) -> None:
    await report_task_event(
        redis,
        agent_id=agent_id,
        task_id=task_id,
        pipeline_id=pipeline_id,
        event_type="task_started",
    )


async def report_task_progress(
    redis: aioredis.Redis,
    *,
    agent_id: str | uuid.UUID,
    task_id: str | uuid.UUID,
    pipeline_id: str | uuid.UUID,
    progress_pct: float = 0.0,
    note: str = "",
) -> None:
    await report_task_event(
        redis,
        agent_id=agent_id,
        task_id=task_id,
        pipeline_id=pipeline_id,
        event_type="task_progress",
        detail={"progress_pct": progress_pct, "note": note},
    )


async def report_task_completed(
    redis: aioredis.Redis,
    *,
    agent_id: str | uuid.UUID,
    task_id: str | uuid.UUID,
    pipeline_id: str | uuid.UUID,
    duration_ms: int = 0,
    token_count: int = 0,
) -> None:
    await report_task_event(
        redis,
        agent_id=agent_id,
        task_id=task_id,
        pipeline_id=pipeline_id,
        event_type="task_completed",
        detail={"duration_ms": duration_ms, "token_count": token_count},
    )


async def report_task_failed(
    redis: aioredis.Redis,
    *,
    agent_id: str | uuid.UUID,
    task_id: str | uuid.UUID,
    pipeline_id: str | uuid.UUID,
    error: str,
    attempts: int = 1,
) -> None:
    await report_task_event(
        redis,
        agent_id=agent_id,
        task_id=task_id,
        pipeline_id=pipeline_id,
        event_type="task_failed",
        detail={"error": error, "attempts": attempts},
    )


# ── Orchestrator event subscriber ─────────────────────────────────────────────


async def subscribe_orchestrator_events(
    redis: aioredis.Redis,
) -> AsyncGenerator[dict[str, Any], None]:
    """
    Async generator yielding decoded agent status event dicts.

    Intended for the orchestrator or a monitoring component to observe all
    agent lifecycle events in real time.
    """
    channel = agent_status_channel()
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel)
    logger.debug("Subscribed to orchestrator event channel: %s", channel)
    try:
        async for raw in pubsub.listen():
            if raw["type"] != "message":
                continue
            try:
                yield json.loads(raw["data"])
            except json.JSONDecodeError:
                logger.warning("Unparseable event on %s", channel)
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()
