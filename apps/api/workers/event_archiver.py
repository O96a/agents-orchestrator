"""
workers/event_archiver.py — Periodic event archival / auto-deletion.
Phase 10, Task 10.9

Deletes Event rows older than EVENT_RETENTION_DAYS (default 90) once per day.
The retention window is configurable via the EVENT_RETENTION_DAYS environment
variable (added to core/config.py).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete

from core.config import settings
from core.database import AsyncSessionLocal
from core.redis_client import get_redis
from models.event import Event

logger = logging.getLogger(__name__)

_TICK_INTERVAL = 3600       # check every hour; only runs deletion once per day
_archiver_task: asyncio.Task | None = None
_running: bool = False


async def _should_run() -> bool:
    """Idempotent guard: returns True once per calendar day (UTC)."""
    redis = await get_redis()
    today_key = datetime.now(tz=timezone.utc).strftime("archiver:ran:%Y-%m-%d")
    already = await redis.get(today_key)
    if already:
        return False
    await redis.setex(today_key, 90_000, "1")  # 25-hour guard
    return True


async def _archive_once() -> None:
    if not await _should_run():
        return

    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=settings.event_retention_days)
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            delete(Event).where(Event.ts < cutoff)
        )
        await db.commit()
        deleted = result.rowcount
        if deleted:
            logger.info("event_archiver: deleted %d events older than %d days", deleted, settings.event_retention_days)
        else:
            logger.debug("event_archiver: no events to delete today")


async def _archiver_loop() -> None:
    global _running
    logger.info("event_archiver: started (retention=%dd)", settings.event_retention_days)
    while _running:
        try:
            await _archive_once()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error("event_archiver: error: %s", exc)
        await asyncio.sleep(_TICK_INTERVAL)
    logger.info("event_archiver: stopped")


def start_archiver() -> None:
    """Start the event archiver background task. Call once on startup."""
    global _archiver_task, _running
    if _archiver_task and not _archiver_task.done():
        return
    _running = True
    _archiver_task = asyncio.create_task(_archiver_loop(), name="event-archiver")


async def stop_archiver() -> None:
    """Cancel and await the event archiver background task."""
    global _archiver_task, _running
    _running = False
    if _archiver_task and not _archiver_task.done():
        _archiver_task.cancel()
        try:
            await _archiver_task
        except asyncio.CancelledError:
            pass
    _archiver_task = None
