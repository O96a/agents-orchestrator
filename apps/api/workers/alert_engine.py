"""
workers/alert_engine.py — Rule-based alert engine.
Phase 10, Task 10.6

Evaluates alert rules on a configurable interval:
  * consecutive_failures  — agent has N consecutive task failures
  * agent_down            — agent status is "error"
  * queue_depth           — pending task count exceeds threshold
  * token_budget          — daily token consumption exceeds limit

Each fired alert is delivered via notification_service.notify_system_alert and
throttled by a Redis lock so the same alert is not repeated within _COOL_DOWN.
"""

from __future__ import annotations

import asyncio
import logging
import time

import psutil
from sqlalchemy import func, select

from core.config import settings
from core.database import AsyncSessionLocal
from core.redis_client import get_redis
from core.telemetry import prom_queue_depth
from models.agent import Agent
from models.task import Task
from services import notification_service

logger = logging.getLogger(__name__)

# ── Tunables ──────────────────────────────────────────────────────────────────

_EVAL_INTERVAL = 30          # seconds between rule evaluations
_COOL_DOWN = 300             # seconds before the same alert re-fires
_CONSECUTIVE_FAIL_LIMIT = 3  # number of consecutive task failures
_QUEUE_DEPTH_LIMIT = 200     # task queue depth threshold
_TOKEN_DAILY_LIMIT = 1_000_000  # daily token budget (input + output)

_engine_task: asyncio.Task | None = None
_running: bool = False


# ── Redis alert lock ──────────────────────────────────────────────────────────


async def _can_fire(alert_key: str) -> bool:
    """Return True if the alert has not fired recently (respects cool-down)."""
    redis = await get_redis()
    lock_key = f"alert:fired:{alert_key}"
    already = await redis.get(lock_key)
    if already:
        return False
    await redis.setex(lock_key, _COOL_DOWN, "1")
    return True


async def _fire(alert_key: str, summary: str, detail: str = "") -> None:
    if await _can_fire(alert_key):
        logger.warning("alert_engine [%s]: %s", alert_key, summary)
        await notification_service.notify_system_alert(summary, detail)


# ── Rule evaluators ───────────────────────────────────────────────────────────


async def _rule_consecutive_failures(db) -> None:
    """Fire if any agent has ≥ N consecutive failed tasks."""
    # Fetch agents with at least one failed task recently
    result = await db.execute(
        select(Agent).where(Agent.status.in_(["running", "warning", "error"]))
    )
    agents = list(result.scalars().all())

    for agent in agents:
        # Get last N tasks for this agent ordered by creation time
        task_result = await db.execute(
            select(Task)
            .where(Task.agent_id == agent.id)
            .order_by(Task.created_at.desc())
            .limit(_CONSECUTIVE_FAIL_LIMIT)
        )
        recent_tasks = list(task_result.scalars().all())
        if len(recent_tasks) < _CONSECUTIVE_FAIL_LIMIT:
            continue
        if all(t.status == "failed" for t in recent_tasks):
            await _fire(
                f"consecutive_failures:{agent.id}",
                f"Agent {agent.name} has {_CONSECUTIVE_FAIL_LIMIT} consecutive failures",
                f"Agent ID: {agent.id} | Template: {agent.template_name}",
            )


async def _rule_agent_down(db) -> None:
    """Fire if any agent is in ERROR state."""
    result = await db.execute(
        select(Agent).where(Agent.status == "error")
    )
    for agent in result.scalars().all():
        await _fire(
            f"agent_down:{agent.id}",
            f"Agent {agent.name} is DOWN (status=error)",
            f"Agent ID: {agent.id}",
        )


async def _rule_queue_depth() -> None:
    """Fire if the total pending task queue depth exceeds the limit."""
    try:
        redis = await get_redis()
        keys = await redis.keys(f"{settings.redis_task_stream}:*")
        depth = 0
        for key in keys:
            depth += await redis.xlen(key)
        prom_queue_depth.set(depth)
        if depth >= _QUEUE_DEPTH_LIMIT:
            await _fire(
                "queue_depth_high",
                f"Task queue depth is {depth} (limit: {_QUEUE_DEPTH_LIMIT})",
                "Pipeline throughput may be degraded.",
            )
    except Exception as exc:
        logger.debug("alert_engine: queue_depth scan error: %s", exc)


async def _rule_token_budget(db) -> None:
    """Fire if total tokens used today exceeds the daily budget."""
    from datetime import datetime, timezone, timedelta
    today_start = datetime.now(tz=timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    result = await db.execute(
        select(func.sum(Task.token_input + Task.token_output)).where(
            Task.created_at >= today_start
        )
    )
    daily_tokens = result.scalar_one() or 0
    if daily_tokens >= _TOKEN_DAILY_LIMIT:
        await _fire(
            "token_budget_exceeded",
            f"Daily token budget exceeded: {daily_tokens:,} / {_TOKEN_DAILY_LIMIT:,}",
            "Consider pausing non-critical pipelines.",
        )


# ── Main evaluation loop ──────────────────────────────────────────────────────


async def _eval_once() -> None:
    async with AsyncSessionLocal() as db:
        await _rule_consecutive_failures(db)
        await _rule_agent_down(db)
        await _rule_token_budget(db)
    await _rule_queue_depth()


async def _engine_loop() -> None:
    global _running
    logger.info("alert_engine: started (interval=%ds)", _EVAL_INTERVAL)
    while _running:
        try:
            await _eval_once()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error("alert_engine: eval error: %s", exc)
        await asyncio.sleep(_EVAL_INTERVAL)
    logger.info("alert_engine: stopped")


# ── Public API ────────────────────────────────────────────────────────────────


def start_engine() -> None:
    """Start the alert engine background task. Call once on startup."""
    global _engine_task, _running
    if _engine_task and not _engine_task.done():
        return
    _running = True
    _engine_task = asyncio.create_task(_engine_loop(), name="alert-engine")


async def stop_engine() -> None:
    """Cancel and await the alert engine background task."""
    global _engine_task, _running
    _running = False
    if _engine_task and not _engine_task.done():
        _engine_task.cancel()
        try:
            await _engine_task
        except asyncio.CancelledError:
            pass
    _engine_task = None
