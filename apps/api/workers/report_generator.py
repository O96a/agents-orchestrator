"""
workers/report_generator.py — Scheduled report generation and delivery.
Phase 10, Tasks 10.7 + 10.8

Reports
-------
* **Daily summary**   — runs at midnight UTC; task totals, error rate, top agents.
* **Weekly performance** — runs every Sunday midnight UTC; 7-day aggregates.
* **Error digest**    — runs every hour; lists recent failures if any occurred.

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
from models.task import Task
from services import notification_service

logger = logging.getLogger(__name__)

_TICK_INTERVAL = 3600       # seconds — check every hour
_report_task: asyncio.Task | None = None
_running: bool = False


# ── Report builders ───────────────────────────────────────────────────────────


async def _build_daily_summary() -> str:
    """Compose a daily task-performance summary."""
    now = datetime.now(tz=timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    async with AsyncSessionLocal() as db:
        completed = (await db.execute(
            select(func.count()).where(
                Task.status == "completed",
                Task.created_at >= day_start,
            )
        )).scalar_one()

        failed = (await db.execute(
            select(func.count()).where(
                Task.status == "failed",
                Task.created_at >= day_start,
            )
        )).scalar_one()

        tokens = (await db.execute(
            select(func.sum(Task.token_input + Task.token_output)).where(
                Task.created_at >= day_start
            )
        )).scalar_one() or 0

        agents_total = (await db.execute(
            select(func.count()).select_from(Agent)
        )).scalar_one()

        agents_running = (await db.execute(
            select(func.count()).where(Agent.status == "running")
        )).scalar_one()

    total = completed + failed
    error_rate = round(failed / total * 100, 1) if total else 0.0
    date_str = day_start.strftime("%Y-%m-%d")

    return (
        f"📊 *Daily Summary — {date_str}*\n"
        f"✅ Tasks completed: {completed}\n"
        f"❌ Tasks failed: {failed}\n"
        f"📉 Error rate: {error_rate}%\n"
        f"🔤 Tokens used: {tokens:,}\n"
        f"🤖 Agents: {agents_running} running / {agents_total} total"
    )


async def _build_weekly_summary() -> str:
    """Compose a 7-day performance digest."""
    now = datetime.now(tz=timezone.utc)
    week_start = now - timedelta(days=7)

    async with AsyncSessionLocal() as db:
        completed = (await db.execute(
            select(func.count()).where(
                Task.status == "completed",
                Task.created_at >= week_start,
            )
        )).scalar_one()

        failed = (await db.execute(
            select(func.count()).where(
                Task.status == "failed",
                Task.created_at >= week_start,
            )
        )).scalar_one()

        tokens = (await db.execute(
            select(func.sum(Task.token_input + Task.token_output)).where(
                Task.created_at >= week_start
            )
        )).scalar_one() or 0

    total = completed + failed
    error_rate = round(failed / total * 100, 1) if total else 0.0
    from_str = week_start.strftime("%Y-%m-%d")
    to_str = now.strftime("%Y-%m-%d")

    return (
        f"📈 *Weekly Performance Report ({from_str} → {to_str})*\n"
        f"✅ Tasks completed: {completed}\n"
        f"❌ Tasks failed: {failed}\n"
        f"📉 Error rate: {error_rate}%\n"
        f"🔤 Tokens used: {tokens:,}"
    )


async def _build_error_digest() -> str | None:
    """Return an error digest if there were failures in the last hour, else None."""
    now = datetime.now(tz=timezone.utc)
    hour_start = now - timedelta(hours=1)

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Task).where(
                Task.status == "failed",
                Task.created_at >= hour_start,
            ).limit(10)
        )
        failed_tasks = list(result.scalars().all())

    if not failed_tasks:
        return None

    lines = [f"🚨 *Error Digest — last hour ({len(failed_tasks)} failures)*"]
    for t in failed_tasks[:5]:
        lines.append(f"• Task `{str(t.id)[:8]}` | role: {t.role} | attempts: {t.attempts}")
    if len(failed_tasks) > 5:
        lines.append(f"... and {len(failed_tasks) - 5} more")
    return "\n".join(lines)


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

    # Hourly error digest — if there are failures
    hour_key = now.strftime("error-digest:%Y-%m-%dT%H")
    if not await _already_sent(hour_key, 3_600):
        digest = await _build_error_digest()
        if digest:
            await notification_service.notify(
                "system.alert",
                digest,
                payload={"report_type": "error_digest"},
                force=True,
            )
            logger.info("report_generator: error digest sent")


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
