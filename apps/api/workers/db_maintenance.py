"""
workers/db_maintenance.py — Scheduled VACUUM ANALYZE and connection pool health.
Phase 12, Task 12.6

* Runs VACUUM ANALYZE on core tables once every 24 hours.
* VACUUM requires autocommit (cannot run inside a transaction).
* Logs timing so we can observe in Grafana/Prometheus.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

from sqlalchemy import text

from core.database import AsyncSessionLocal, engine

logger = logging.getLogger(__name__)

# Tables most likely to accumulate dead tuples due to high UPDATE/DELETE volume
_TABLES = [
    "tasks",
    "pipelines",
    "agents",
    "events",
    "agent_metrics",
    "metric_aggregates",
    "orchestrator_sessions",
]

_VACUUM_INTERVAL_S: int = 86_400  # 24 hours
_task: asyncio.Task | None = None


async def _run_vacuum_analyze() -> None:
    """Execute VACUUM ANALYZE on each tracked table with autocommit."""
    logger.info("Database maintenance: starting VACUUM ANALYZE run")
    start = time.monotonic()

    try:
        # Must use raw connection with AUTOCOMMIT isolation level
        async with engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            for table in _TABLES:
                try:
                    t0 = time.monotonic()
                    await conn.execute(text(f"VACUUM ANALYZE {table}"))  # noqa: S608 — table names are hard-coded
                    elapsed = int((time.monotonic() - t0) * 1000)
                    logger.info(
                        "VACUUM ANALYZE %s: %dms", table, elapsed
                    )
                except Exception as table_exc:
                    logger.warning("VACUUM ANALYZE %s failed: %s", table, table_exc)
    except Exception as exc:
        logger.error("Database maintenance run failed: %s", exc)
        return

    total_ms = int((time.monotonic() - start) * 1000)
    logger.info(
        "Database maintenance complete at %s (total %dms)",
        datetime.now(timezone.utc).isoformat(),
        total_ms,
    )


async def _check_pool_health() -> None:
    """
    Sanity-check the connection pool by running a lightweight query.
    Logs pool overflow or connection failures for early alerting.
    """
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
        logger.debug("Connection pool health check: OK")
    except Exception as exc:
        logger.error("Connection pool health check FAILED: %s", exc)


async def _maintenance_loop() -> None:
    """Background loop: pool check on start, then VACUUM every 24 h."""
    # Immediate pool health check on startup
    await _check_pool_health()

    while True:
        await asyncio.sleep(_VACUUM_INTERVAL_S)
        await _run_vacuum_analyze()
        await _check_pool_health()


def start_maintenance() -> None:
    """Start the background maintenance task (called from main.py lifespan)."""
    global _task
    _task = asyncio.create_task(
        _maintenance_loop(), name="db-maintenance"
    )
    logger.info(
        "Database maintenance worker started (interval=%d s)", _VACUUM_INTERVAL_S
    )


async def stop_maintenance() -> None:
    """Cancel the maintenance task gracefully (called from main.py lifespan)."""
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
    logger.info("Database maintenance worker stopped")
