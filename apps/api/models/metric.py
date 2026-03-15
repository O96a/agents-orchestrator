"""
models/metric.py — MetricAggregate ORM model for 1-minute PostgreSQL aggregates.
Phase 3, Task 3.10
"""

import uuid

from sqlalchemy import DateTime, Float, Integer, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class MetricAggregate(Base):
    __tablename__ = "metric_aggregates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    bucket_time: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    cpu_avg_pct: Mapped[float] = mapped_column(Float, nullable=False)
    ram_used_gb: Mapped[float] = mapped_column(Float, nullable=False)
    disk_free_gb: Mapped[float] = mapped_column(Float, nullable=False)
    net_sent_mbs: Mapped[float] = mapped_column(Float, nullable=False)
    net_recv_mbs: Mapped[float] = mapped_column(Float, nullable=False)
    agents_running: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
