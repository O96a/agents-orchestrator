"""
workers/pipeline_monitor.py — Pipeline monitor background worker.

Task 6.7: Polls every 5 seconds, detects stale/stuck pipelines,
updates pipeline status, and broadcasts updates via WebSocket (Redis pub/sub).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone, timedelta

from sqlalchemy import select

from core.database import AsyncSessionLocal
from core.redis_client import get_redis
from models.pipeline import Pipeline
from models.task import Task

logger = logging.getLogger(__name__)

_POLL_INTERVAL = 5  # seconds
_STALE_RUNNING_MINUTES = 30  # pipelines running > 30 min without task progress → stale
_monitor_task: asyncio.Task | None = None


async def _get_task_statuses(pipeline_id, db) -> dict[str, str]:
    result = await db.execute(
        select(Task).where(Task.pipeline_id == pipeline_id)
    )
    return {str(t.id): t.status for t in result.scalars().all()}


async def _broadcast(pipeline_id: str, status: str, task_statuses: dict[str, str]) -> None:
    try:
        redis = await get_redis()
        payload = json.dumps({
            "type": "pipeline_update",
            "pipeline_id": pipeline_id,
            "status": status,
            "task_statuses": task_statuses,
            "ts": time.time(),
        })
        await redis.publish(f"pipeline:{pipeline_id}:updates", payload)
    except Exception as exc:
        logger.warning("Monitor broadcast failed: %s", exc)


async def _check_pipelines() -> None:
    """Single monitor poll cycle — detect stale pipelines and update statuses."""
    async with AsyncSessionLocal() as db:
        # Find running pipelines
        result = await db.execute(
            select(Pipeline).where(Pipeline.status == "running")
        )
        running = list(result.scalars().all())

        for pipeline in running:
            task_statuses = await _get_task_statuses(pipeline.id, db)

            # Check for completed pipelines: all tasks done
            all_done = all(
                s in ("completed", "cancelled", "failed")
                for s in task_statuses.values()
            )
            any_failed = any(s == "failed" for s in task_statuses.values())

            if all_done and not pipeline.result:
                # Tasks are done but pipeline wasn't closed — mark appropriately
                final_status = "failed" if any_failed else "completed"
                pipeline.status = final_status
                pipeline.completed_at = datetime.now(timezone.utc)
                await db.commit()
                await _broadcast(str(pipeline.id), final_status, task_statuses)
                logger.info("Monitor closed stale-open pipeline %s → %s", pipeline.id, final_status)
                continue

            # Detect truly stale pipelines (running too long with no recent task activity)
            if pipeline.started_at:
                started = pipeline.started_at
                if started.tzinfo is None:
                    started = started.replace(tzinfo=timezone.utc)
                age = datetime.now(timezone.utc) - started

                if age > timedelta(minutes=_STALE_RUNNING_MINUTES):
                    # Check if any task completed recently (within last 5 min)
                    tasks_result = await db.execute(
                        select(Task).where(Task.pipeline_id == pipeline.id)
                    )
                    all_tasks = list(tasks_result.scalars().all())
                    recently_active = any(
                        t.completed_at
                        and (
                            datetime.now(timezone.utc) -
                            (t.completed_at if t.completed_at.tzinfo else t.completed_at.replace(tzinfo=timezone.utc))
                        ).total_seconds() < 300
                        for t in all_tasks
                    )

                    if not recently_active:
                        pipeline.status = "failed"
                        pipeline.completed_at = datetime.now(timezone.utc)
                        for t in all_tasks:
                            if t.status in ("pending", "running"):
                                t.status = "failed"
                                t.completed_at = datetime.now(timezone.utc)
                        await db.commit()
                        await _broadcast(str(pipeline.id), "failed", task_statuses)
                        logger.warning(
                            "Pipeline %s marked failed — stale after %d minutes",
                            pipeline.id,
                            age.seconds // 60,
                        )
                        continue

            # Regular heartbeat broadcast for active pipelines
            await _broadcast(str(pipeline.id), "running", task_statuses)


async def _monitor_loop() -> None:
    """Main monitor loop — runs indefinitely until cancelled."""
    logger.info("Pipeline monitor started (poll interval: %ss)", _POLL_INTERVAL)
    _boost_counter = 0
    while True:
        try:
            await _check_pipelines()
            # Run priority aging every ~5 min (60 cycles × 5 s)
            _boost_counter += 1
            if _boost_counter >= 60:
                from services.task_queue import boost_stale_tasks
                await boost_stale_tasks(age_minutes=30, boost_amount=1)
                _boost_counter = 0
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error("Pipeline monitor error: %s", exc)
        await asyncio.sleep(_POLL_INTERVAL)
    logger.info("Pipeline monitor stopped")


def start_monitor() -> None:
    """Start the pipeline monitor background task. Call once at app startup."""
    global _monitor_task
    if _monitor_task is None or _monitor_task.done():
        _monitor_task = asyncio.create_task(
            _monitor_loop(),
            name="pipeline-monitor",
        )
        logger.info("Pipeline monitor task created")


async def stop_monitor() -> None:
    """Stop the pipeline monitor gracefully. Call at app shutdown."""
    global _monitor_task
    if _monitor_task and not _monitor_task.done():
        _monitor_task.cancel()
        try:
            await _monitor_task
        except asyncio.CancelledError:
            pass
        _monitor_task = None
        logger.info("Pipeline monitor stopped cleanly")
