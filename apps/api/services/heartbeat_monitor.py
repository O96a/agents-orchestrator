"""
services/heartbeat_monitor.py — Agent heartbeat TTL monitor.
Phase 10, Task 10.5

Architecture
------------
* A background asyncio task polls Redis every POLL_INTERVAL seconds.
* For each running agent it checks the `heartbeat:{agent_id}` key's last-seen
  timestamp stored as a Unix float.
* 30 s without a heartbeat → WARNING notification + agent status = "warning".
* 60 s without a heartbeat → ERROR notification + agent auto-stopped.

Heartbeat keys are written by agents/containers via `agent_worker.py` as:
    redis.setex(f"heartbeat:{agent.id}", ttl=120, value=time.time())

The monitor reads the stored float and calculates elapsed time on its own clock.
"""

from __future__ import annotations

import asyncio
import logging
import time

from core.database import AsyncSessionLocal
from core.redis_client import get_redis
from models.agent import Agent
from services import notification_service
from sqlalchemy import select

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

_POLL_INTERVAL = 10         # seconds between heartbeat scans
_WARN_THRESHOLD = 30        # seconds before issuing warning
_STOP_THRESHOLD = 60        # seconds before auto-stopping agent

_monitor_task: asyncio.Task | None = None
_running: bool = False

# Track which agents have already received a WARNING to avoid repeat messages
_warned: set[str] = set()


# ── Internal helpers ──────────────────────────────────────────────────────────


async def _auto_stop(agent: Agent, db) -> None:
    """Stop the agent container and mark it ERROR."""
    from services.agent_manager import stop_agent

    try:
        await stop_agent(db, agent)
        agent.status = "error"
        db.add(agent)
        await db.commit()
    except Exception as exc:
        logger.error("heartbeat_monitor: failed to auto-stop agent %s: %s", agent.id, exc)


async def _scan_once() -> None:
    """Single heartbeat scan pass across all running agents."""
    now = time.time()
    redis = await get_redis()

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Agent).where(Agent.status.in_(["running", "warning"]))
        )
        agents = list(result.scalars().all())

    for agent in agents:
        agent_id = str(agent.id)
        try:
            raw = await redis.get(f"heartbeat:{agent_id}")
        except Exception:
            raw = None

        if raw is None:
            # No heartbeat key present — could be just starting; skip
            continue

        try:
            last_seen = float(raw)
        except ValueError:
            continue

        elapsed = now - last_seen

        if elapsed >= _STOP_THRESHOLD:
            logger.warning(
                "heartbeat_monitor: agent %s silent for %.0f s — auto-stopping",
                agent_id,
                elapsed,
            )
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(Agent).where(Agent.id == agent.id))
                fresh = result.scalar_one_or_none()
                if fresh and fresh.status in ("running", "warning"):
                    await _auto_stop(fresh, db)
            _warned.discard(agent_id)
            await notification_service.notify_system_alert(
                f"Agent {agent.name} auto-stopped",
                f"No heartbeat for {elapsed:.0f}s — agent marked ERROR.",
            )

        elif elapsed >= _WARN_THRESHOLD and agent_id not in _warned:
            logger.warning(
                "heartbeat_monitor: agent %s silent for %.0f s — warning",
                agent_id,
                elapsed,
            )
            _warned.add(agent_id)
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(Agent).where(Agent.id == agent.id))
                fresh = result.scalar_one_or_none()
                if fresh and fresh.status == "running":
                    fresh.status = "warning"
                    db.add(fresh)
                    await db.commit()
            await notification_service.notify_system_alert(
                f"Agent {agent.name} heartbeat warning",
                f"No heartbeat for {elapsed:.0f}s (auto-stop at {_STOP_THRESHOLD}s).",
            )

        else:
            # Agent is healthy — clear any previous warning
            _warned.discard(agent_id)


async def _monitor_loop() -> None:
    global _running
    logger.info("heartbeat_monitor: started (warn=%ds stop=%ds)", _WARN_THRESHOLD, _STOP_THRESHOLD)
    while _running:
        try:
            await _scan_once()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error("heartbeat_monitor: scan error: %s", exc)
        await asyncio.sleep(_POLL_INTERVAL)
    logger.info("heartbeat_monitor: stopped")


# ── Public API ────────────────────────────────────────────────────────────────


def start_monitor() -> None:
    """Start the heartbeat background task. Call once on application startup."""
    global _monitor_task, _running
    if _monitor_task and not _monitor_task.done():
        return
    _running = True
    _monitor_task = asyncio.create_task(_monitor_loop(), name="heartbeat-monitor")


async def stop_monitor() -> None:
    """Cancel and await the heartbeat background task."""
    global _monitor_task, _running
    _running = False
    if _monitor_task and not _monitor_task.done():
        _monitor_task.cancel()
        try:
            await _monitor_task
        except asyncio.CancelledError:
            pass
    _monitor_task = None
