"""
core/database.py — SQLAlchemy async engine, session factory, connection pool.
Task 1.4 / Issue #16: connection pool optimisation.
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import event

from core.config import settings

# ── Prometheus pool metrics — imported from the canonical registry ─────────────
# (core/telemetry.py owns the gauge definitions to prevent duplicate registration)
from core.telemetry import (  # noqa: E402
    prom_db_pool_size as _pool_size_gauge,
    prom_db_pool_checked_out as _pool_checked_out,
    prom_db_pool_overflow as _pool_overflow,
    prom_db_pool_checked_in as _pool_checked_in,
)

engine = create_async_engine(
    settings.database_url,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_timeout=settings.db_pool_timeout,
    pool_recycle=settings.db_pool_recycle,
    pool_pre_ping=settings.db_pool_pre_ping,
    echo=settings.debug,
)


def _update_pool_metrics(dbapi_connection, connection_record, connection_proxy=None) -> None:  # noqa: ARG001
    """Refresh Prometheus gauges from the underlying sync pool."""
    try:
        pool = engine.sync_engine.pool
        _pool_size_gauge.set(pool.size())
        _pool_checked_out.set(pool.checkedout())
        _pool_overflow.set(pool.overflow())
        _pool_checked_in.set(pool.checkedin())
    except Exception:  # pragma: no cover
        pass


# Update metrics whenever a connection is checked out or returned
event.listen(engine.sync_engine, "checkout", _update_pool_metrics)
event.listen(engine.sync_engine, "checkin", _update_pool_metrics)

# Initialise gauges with configured values at import time
_pool_size_gauge.set(settings.db_pool_size)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


class Base(DeclarativeBase):
    """Base class for all ORM models."""
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency: yield an async database session and close it after use."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
