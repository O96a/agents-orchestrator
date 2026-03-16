"""Create orchestrator_sessions and agent_metrics tables.

Revision ID: 0003_orchestrator_sessions
Revises: 0002_metric_aggregates
Create Date: 2026-03-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0003_orchestrator_sessions"
down_revision: Union[str, None] = "0002_metric_aggregates"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(conn, table_name: str) -> bool:
    return inspect(conn).has_table(table_name)


def _index_exists(conn, index_name: str, table_name: str) -> bool:
    indexes = inspect(conn).get_indexes(table_name)
    return any(idx["name"] == index_name for idx in indexes)


def upgrade() -> None:
    conn = op.get_bind()

    # orchestrator_sessions (may already exist from initial migration)
    if not _table_exists(conn, "orchestrator_sessions"):
        op.create_table(
            "orchestrator_sessions",
            sa.Column(
                "id",
                UUID(as_uuid=True),
                primary_key=True,
                server_default=sa.text("gen_random_uuid()"),
            ),
            sa.Column(
                "user_id",
                UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("title", sa.String(200), nullable=True),
            sa.Column("messages", JSONB, nullable=False, server_default="[]"),
            sa.Column("context", JSONB, nullable=False, server_default="{}"),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("NOW()"),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("NOW()"),
            ),
        )

    if not _index_exists(conn, "idx_orchestrator_sessions_user", "orchestrator_sessions"):
        op.create_index(
            "idx_orchestrator_sessions_user",
            "orchestrator_sessions",
            ["user_id", "updated_at"],
        )

    # agent_metrics (may already exist from initial migration)
    if not _table_exists(conn, "agent_metrics"):
        op.create_table(
            "agent_metrics",
            sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
            sa.Column(
                "agent_id",
                UUID(as_uuid=True),
                sa.ForeignKey("agents.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "task_id",
                UUID(as_uuid=True),
                sa.ForeignKey("tasks.id"),
                nullable=True,
            ),
            sa.Column("duration_ms", sa.Integer, nullable=False),
            sa.Column("token_input", sa.Integer, nullable=False, server_default="0"),
            sa.Column("token_output", sa.Integer, nullable=False, server_default="0"),
            sa.Column("model_used", sa.String(50), nullable=True),
            sa.Column("used_fallback", sa.Boolean, nullable=False, server_default="false"),
            sa.Column("success", sa.Boolean, nullable=False, server_default="true"),
            sa.Column(
                "ts",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("NOW()"),
            ),
        )

    if not _index_exists(conn, "idx_agent_metrics_agent", "agent_metrics"):
        op.create_index(
            "idx_agent_metrics_agent",
            "agent_metrics",
            ["agent_id", "ts"],
        )


def downgrade() -> None:
    op.drop_index("idx_agent_metrics_agent", table_name="agent_metrics")
    op.drop_table("agent_metrics")
    op.drop_index("idx_orchestrator_sessions_user", table_name="orchestrator_sessions")
    op.drop_table("orchestrator_sessions")
