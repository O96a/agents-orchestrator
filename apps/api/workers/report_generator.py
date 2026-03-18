"""
workers/report_generator.py — Scheduled report generation and delivery.

Reports
-------
* **Daily summary**   — runs at midnight UTC; agent status totals.
* **Weekly digest**   — runs every Monday UTC; 7-day agent overview.

Delivery
--------
Reports are delivered via `notification_service` (Telegram, dashboard pub/sub).
An hourly tick checks the clock and fires the appropriate report.
Redis keys are used as idempotency guards so the same report is never sent twice
in a calendar window.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from core.database import AsyncSessionLocal
from core.redis_client import get_redis
from models.agent import Agent
from services import notification_service

logger = logging.getLogger(__name__)

_TICK_INTERVAL = 3600       # seconds — check every hour
_report_task: asyncio.Task | None = None
_running: bool = False


# ── Report builders ───────────────────────────────────────────────────────────


async def _build_daily_summary() -> str:
    """Compose a daily agent activity summary."""
    now = datetime.now(tz=timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    date_str = day_start.strftime("%Y-%m-%d")

    async with AsyncSessionLocal() as db:
        agents_total = (await db.execute(
            select(func.count()).select_from(Agent)
        )).scalar_one()

        agents_running = (await db.execute(
            select(func.count()).where(Agent.status == "running")
        )).scalar_one()

        agents_error = (await db.execute(
            select(func.count()).where(Agent.status == "error")
        )).scalar_one()

    return (
        f"\U0001F4CA *Daily Summary \u2014 {date_str}*\n"
        f"\U0001F916 Agents running: {agents_running}\n"
        f"\U0001F4CB Agents total: {agents_total}\n"
        f"\u274C Agents in error: {agents_error}"
    )


async def _build_weekly_summary() -> str:
    """Compose a 7-day agent activity digest."""
    now = datetime.now(tz=timezone.utc)
    from_str = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    to_str = now.strftime("%Y-%m-%d")

    async with AsyncSessionLocal() as db:
        agents_total = (await db.execute(
            select(func.count()).select_from(Agent)
        )).scalar_one()
        agents_running = (await db.execute(
            select(func.count()).where(Agent.status == "running")
        )).scalar_one()

    return (
        f"\U0001F4C8 *Weekly Report ({from_str} \u2192 {to_str})*\n"
        f"\U0001F916 Agents running: {agents_running} / {agents_total} total"
    )


# ── Idempotency guards ────────────────────────────────────────────────────────


async def _already_sent(key: str, ttl: int) -> bool:
    redis = await get_redis()
    exists = await redis.get(f"report:sent:{key}")
    if exists:
        return True
    await redis.setex(f"report:sent:{key}", ttl, "1")
    return False


# ── Report scheduler ──────────────────────────────────────────────────────────


async def _maybe_send_reports() -> None:
    now = datetime.now(tz=timezone.utc)

    # Daily summary — once per calendar day at/after midnight
    day_key = now.strftime("daily:%Y-%m-%d")
    if not await _already_sent(day_key, 90_000):   # 25-hour guard
        report = await _build_daily_summary()
        await notification_service.notify(
            "system.alert",
            report,
            payload={"report_type": "daily"},
            force=True,
        )
        logger.info("report_generator: daily summary sent")

    # Weekly summary — once per week on Monday UTC
    if now.weekday() == 0:   # Monday
        week_key = now.strftime("weekly:%Y-W%W")
        if not await _already_sent(week_key, 7 * 86_400):
            report = await _build_weekly_summary()
            await notification_service.notify(
                "system.alert",
                report,
                payload={"report_type": "weekly"},
                force=True,
            )
            logger.info("report_generator: weekly summary sent")


# ── Background loop ───────────────────────────────────────────────────────────


async def _report_loop() -> None:
    global _running
    logger.info("report_generator: started (tick=%ds)", _TICK_INTERVAL)
    while _running:
        try:
            await _maybe_send_reports()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error("report_generator: error: %s", exc)
        await asyncio.sleep(_TICK_INTERVAL)
    logger.info("report_generator: stopped")


# ── Public API ────────────────────────────────────────────────────────────────


def start_generator() -> None:
    """Start the report generator background task. Call once on startup."""
    global _report_task, _running
    if _report_task and not _report_task.done():
        return
    _running = True
    _report_task = asyncio.create_task(_report_loop(), name="report-generator")


async def stop_generator() -> None:
    """Cancel and await the report generator background task."""
    global _report_task, _running
    _running = False
    if _report_task and not _report_task.done():
        _report_task.cancel()
        try:
            await _report_task
        except asyncio.CancelledError:
            pass
    _report_task = None
