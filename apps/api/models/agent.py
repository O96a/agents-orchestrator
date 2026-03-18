"""
models/agent.py — Simplified Agent ORM model (container orchestrator only).

Issue #86: Agents-orchestrator is now a pure container orchestrator. Agent intelligence
(memory, sessions, state) lives inside the spawned OpenClaw / Claude Code
container. The Agent row is just a handle to the running Docker container.
"""

import uuid

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # template: 'openclaw' or 'claude-code'
    template: Mapped[str] = mapped_column(String(50), nullable=False)
    image: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="isolated")
    container_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # URL to reach the agent's API inside the container (if exposed)
    container_url: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Resource overrides used at spawn time (memory, cpu)
    resources: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    spawned_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    last_heartbeat: Mapped[DateTime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
