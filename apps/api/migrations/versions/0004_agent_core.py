"""Agent Core enhancements — issues #1 #5 #8 #21 #34.

Revision ID: 0004_agent_core
Revises: 0003_orchestrator_sessions
Create Date: 2026-03-17
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0004_agent_core"
down_revision: Union[str, None] = "0003_orchestrator_sessions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Issue #8 — quotas column on agents
    op.add_column("agents", sa.Column("quotas", JSONB, nullable=False, server_default="{}"))

    # Issue #1 — enhanced agent_versions columns
    op.add_column("agent_versions", sa.Column("config_snapshot", JSONB, nullable=False, server_default="{}"))
    op.add_column("agent_versions", sa.Column("changelog", sa.Text, nullable=True))
    op.add_column(
        "agent_versions",
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )

    # Issue #5 — agent_memories table
    op.create_table(
        "agent_memories",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(200), nullable=False),
        sa.Column("value", JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_agent_memories_agent", "agent_memories", ["agent_id"])
    op.create_index("idx_agent_memories_agent_key", "agent_memories", ["agent_id", "key"], unique=True)

    # Issue #21 — agent_states table
    op.create_table(
        "agent_states",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", UUID(as_uuid=True), nullable=True),
        sa.Column("state", JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_agent_states_agent", "agent_states", ["agent_id"])

    # Issue #34 — agent_status_history table
    op.create_table(
        "agent_status_history",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_status", sa.String(20), nullable=True),
        sa.Column("to_status", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("container_id", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_agent_status_history_agent", "agent_status_history", ["agent_id"])


def downgrade() -> None:
    op.drop_table("agent_status_history")
    op.drop_table("agent_states")
    op.drop_index("idx_agent_memories_agent_key", "agent_memories")
    op.drop_index("idx_agent_memories_agent", "agent_memories")
    op.drop_table("agent_memories")
    op.drop_column("agent_versions", "created_by")
    op.drop_column("agent_versions", "changelog")
    op.drop_column("agent_versions", "config_snapshot")
    op.drop_column("agents", "quotas")
