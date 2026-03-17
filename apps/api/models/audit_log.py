"""
models/audit_log.py — AuditLog ORM model for issue #9.

Records all user and system actions with resource context, enabling
compliance reporting and per-resource activity timelines.
"""

import uuid

from sqlalchemy import DateTime, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    timestamp: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    actor_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="user"
    )  # user | system | agent | pipeline
    action: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )  # create | update | delete | spawn | stop | pause | resume | login | logout | …
    resource_type: Mapped[str | None] = mapped_column(
        String(50), nullable=True, index=True
    )  # agent | pipeline | template | setting | user | api_key | …
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        # Composite index: resource_type + resource_id for timeline queries
        Index("ix_audit_resource", "resource_type", "resource_id"),
        # Latest-first on user timeline
        Index("ix_audit_user_ts", "user_id", "timestamp"),
    )
