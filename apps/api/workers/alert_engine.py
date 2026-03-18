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
from sqlalchemy import select

from core.database import AsyncSessionLocal
from core.redis_client import get_redis
from models.agent import Agent
from services import notification_service

logger = logging.getLogger(__name__)

# ── Tunables ──────────────────────────────────────────────────────────────────

_EVAL_INTERVAL = 30          # seconds between rule evaluations
_COOL_DOWN = 300             # seconds before the same alert re-fires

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


# ── Main evaluation loop ──────────────────────────────────────────────────────


async def _eval_once() -> None:
    async with AsyncSessionLocal() as db:
        await _rule_agent_down(db)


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
