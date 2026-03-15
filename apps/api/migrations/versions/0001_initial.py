"""Initial migration — create all 14 tables.

Revision ID: 0001_initial
Revises:
Create Date: 2026-03-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. users
    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="user"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("permissions", JSONB, nullable=False, server_default="{}"),
        sa.Column("channel_ids", JSONB, nullable=False, server_default="{}"),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )

    # 2. api_keys
    op.create_table(
        "api_keys",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("key_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )

    # 3. pipeline_templates (must be before pipelines due to FK)
    op.create_table(
        "pipeline_templates",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("category", sa.String(50), nullable=True),
        sa.Column("plan", JSONB, nullable=False),
        sa.Column("variables", JSONB, nullable=False, server_default="[]"),
        sa.Column("use_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )

    # 4. agents
    op.create_table(
        "agents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("template_name", sa.String(100), nullable=False),
        sa.Column("template_version", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("mode", sa.String(20), nullable=False, server_default="isolated"),
        sa.Column("container_id", sa.String(100), nullable=True),
        sa.Column("config_override", JSONB, nullable=False, server_default="{}"),
        sa.Column("persistence", sa.String(20), nullable=False, server_default="stateful"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("spawned_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("last_heartbeat", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("task_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("metadata", JSONB, nullable=False, server_default="{}"),
    )
    op.create_index("idx_agents_status", "agents", ["status"])
    op.create_index("idx_agents_template", "agents", ["template_name"])

    # 5. agent_versions
    op.create_table(
        "agent_versions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("template_name", sa.String(100), nullable=False),
        sa.Column("template_version", sa.String(20), nullable=False),
        sa.Column("config_override", JSONB, nullable=False, server_default="{}"),
        sa.Column("change_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_agent_versions_agent", "agent_versions", ["agent_id"])

    # 6. pipelines
    op.create_table(
        "pipelines",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("user_input", sa.Text, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("channel_user_id", sa.String(200), nullable=True),
        sa.Column("template_id", UUID(as_uuid=True), sa.ForeignKey("pipeline_templates.id"), nullable=True),
        sa.Column("result", sa.Text, nullable=True),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_pipelines_status", "pipelines", ["status"])
    op.create_index("idx_pipelines_created_by", "pipelines", ["created_by"])

    # 7. tasks
    op.create_table(
        "tasks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("pipeline_id", UUID(as_uuid=True), sa.ForeignKey("pipelines.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id"), nullable=True),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("prompt", sa.Text, nullable=False),
        sa.Column("depends_on", ARRAY(UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("is_feedback", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("feedback_for", UUID(as_uuid=True), sa.ForeignKey("tasks.id"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("priority", sa.Integer, nullable=False, server_default="5"),
        sa.Column("result", sa.Text, nullable=True),
        sa.Column("token_input", sa.Integer, nullable=False, server_default="0"),
        sa.Column("token_output", sa.Integer, nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer, nullable=True),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer, nullable=False, server_default="3"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_tasks_pipeline", "tasks", ["pipeline_id"])
    op.create_index("idx_tasks_agent_status", "tasks", ["agent_id", "status"])
    op.create_index("idx_tasks_status", "tasks", ["status"])

    # 8. events
    op.create_table(
        "events",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("pipeline_id", UUID(as_uuid=True), sa.ForeignKey("pipelines.id"), nullable=True),
        sa.Column("task_id", UUID(as_uuid=True), sa.ForeignKey("tasks.id"), nullable=True),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id"), nullable=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("data", JSONB, nullable=False, server_default="{}"),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_events_type", "events", ["event_type"])
    op.create_index("idx_events_ts", "events", ["ts"])
    op.create_index("idx_events_agent", "events", ["agent_id"])
    op.create_index("idx_events_pipeline", "events", ["pipeline_id"])

    # 9. agent_metrics
    op.create_table(
        "agent_metrics",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", UUID(as_uuid=True), sa.ForeignKey("tasks.id"), nullable=True),
        sa.Column("duration_ms", sa.Integer, nullable=False),
        sa.Column("token_input", sa.Integer, nullable=False, server_default="0"),
        sa.Column("token_output", sa.Integer, nullable=False, server_default="0"),
        sa.Column("model_used", sa.String(50), nullable=True),
        sa.Column("used_fallback", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("success", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_agent_metrics_agent", "agent_metrics", ["agent_id"])
    op.create_index("idx_agent_metrics_ts", "agent_metrics", ["ts"])

    # 10. schedules
    op.create_table(
        "schedules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id"), nullable=True),
        sa.Column("cron", sa.String(100), nullable=False),
        sa.Column("prompt", sa.Text, nullable=False),
        sa.Column("channel", sa.String(20), nullable=False, server_default="system"),
        sa.Column("channel_user_id", sa.String(200), nullable=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("run_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_schedules_enabled", "schedules", ["enabled"])

    # 11. messages
    op.create_table(
        "messages",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("channel_user_id", sa.String(200), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("agent_id", UUID(as_uuid=True), sa.ForeignKey("agents.id"), nullable=True),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("pipeline_id", UUID(as_uuid=True), sa.ForeignKey("pipelines.id"), nullable=True),
        sa.Column("metadata", JSONB, nullable=False, server_default="{}"),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_messages_channel_user", "messages", ["channel", "channel_user_id"])
    op.create_index("idx_messages_agent", "messages", ["agent_id"])
    op.create_index("idx_messages_ts", "messages", ["ts"])

    # 12. orchestrator_sessions
    op.create_table(
        "orchestrator_sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=True),
        sa.Column("messages", JSONB, nullable=False, server_default="[]"),
        sa.Column("context", JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_orch_sessions_user", "orchestrator_sessions", ["user_id"])

    # 13. webhooks
    op.create_table(
        "webhooks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("events", ARRAY(sa.String), nullable=False),
        sa.Column("secret", sa.String(200), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("last_triggered", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )

    # 14. tool_plugins + system_settings
    op.create_table(
        "tool_plugins",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("entry_point", sa.String(200), nullable=False),
        sa.Column("config", JSONB, nullable=False, server_default="{}"),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )

    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", JSONB, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )


def downgrade() -> None:
    op.drop_table("system_settings")
    op.drop_table("tool_plugins")
    op.drop_table("webhooks")
    op.drop_index("idx_orch_sessions_user", table_name="orchestrator_sessions")
    op.drop_table("orchestrator_sessions")
    op.drop_index("idx_messages_ts", table_name="messages")
    op.drop_index("idx_messages_agent", table_name="messages")
    op.drop_index("idx_messages_channel_user", table_name="messages")
    op.drop_table("messages")
    op.drop_index("idx_schedules_enabled", table_name="schedules")
    op.drop_table("schedules")
    op.drop_index("idx_agent_metrics_ts", table_name="agent_metrics")
    op.drop_index("idx_agent_metrics_agent", table_name="agent_metrics")
    op.drop_table("agent_metrics")
    op.drop_index("idx_events_pipeline", table_name="events")
    op.drop_index("idx_events_agent", table_name="events")
    op.drop_index("idx_events_ts", table_name="events")
    op.drop_index("idx_events_type", table_name="events")
    op.drop_table("events")
    op.drop_index("idx_tasks_status", table_name="tasks")
    op.drop_index("idx_tasks_agent_status", table_name="tasks")
    op.drop_index("idx_tasks_pipeline", table_name="tasks")
    op.drop_table("tasks")
    op.drop_index("idx_pipelines_created_by", table_name="pipelines")
    op.drop_index("idx_pipelines_status", table_name="pipelines")
    op.drop_table("pipelines")
    op.drop_index("idx_agent_versions_agent", table_name="agent_versions")
    op.drop_table("agent_versions")
    op.drop_index("idx_agents_template", table_name="agents")
    op.drop_index("idx_agents_status", table_name="agents")
    op.drop_table("agents")
    op.drop_table("pipeline_templates")
    op.drop_table("api_keys")
    op.drop_table("users")
