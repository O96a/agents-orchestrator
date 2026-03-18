"""
migrations/versions/0006_simplify_to_orchestrator.py

Issue #86: Simplify agents-orchestrator to be a container orchestrator only.

Changes:
  - Drop tables no longer needed: agent_versions, agent_status_history,
    agent_memories, agent_states, pipelines, pipeline_templates, tasks
  - Drop columns from agents that tracked internal state:
    template_version, version, quotas, persistence, config_override,
    last_active_at, task_count, metadata
  - Add columns to agents: template, image, container_url, resources
  - Rename template_name -> template (varchar 50)
  - Create templates table seeded with openclaw + claude-code
"""

from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_simplify_to_orchestrator"
down_revision: Union[str, None] = "0005_audit_log"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. Drop FK constraints that reference tables we're about to drop ──────
    op.drop_constraint("events_task_id_fkey", "events", type_="foreignkey")
    op.drop_constraint("events_pipeline_id_fkey", "events", type_="foreignkey")
    op.drop_constraint("agent_metrics_task_id_fkey", "agent_metrics", type_="foreignkey")
    op.drop_constraint("messages_pipeline_id_fkey", "messages", type_="foreignkey")

    # Drop columns that referenced dropped tables
    op.drop_column("events", "task_id")
    op.drop_column("events", "pipeline_id")
    op.drop_column("agent_metrics", "task_id")
    op.drop_column("messages", "pipeline_id")

    # ── 2. Drop tables that depended on agents ────────────────────────────────
    # Drop in dependency order: tasks → pipelines → pipeline_templates
    op.drop_table("tasks")
    op.drop_table("pipelines")
    op.drop_table("pipeline_templates")

    # Drop agent sub-tables
    op.drop_table("agent_versions")
    op.drop_table("agent_status_history")
    op.drop_table("agent_memories")
    op.drop_table("agent_states")

    # ── 2. Simplify the agents table ──────────────────────────────────────────
    # Remove old columns
    op.drop_column("agents", "template_version")
    op.drop_column("agents", "version")
    op.drop_column("agents", "quotas")
    op.drop_column("agents", "persistence")
    op.drop_column("agents", "config_override")
    op.drop_column("agents", "last_active_at")
    op.drop_column("agents", "task_count")
    op.drop_column("agents", "metadata")

    # Rename template_name -> template (with a new varchar(50) type)
    op.alter_column("agents", "template_name", new_column_name="template",
                    existing_type=sa.String(100), type_=sa.String(50))

    # Add new columns
    op.add_column("agents", sa.Column("image", sa.String(200), nullable=True))
    op.add_column("agents", sa.Column("container_url", sa.String(200), nullable=True))
    op.add_column("agents", sa.Column(
        "resources", postgresql.JSONB(astext_type=sa.Text()), nullable=True,
        server_default=sa.text("'{}'::jsonb"),
    ))

    # Back-fill image for existing rows (set a sensible default)
    op.execute("UPDATE agents SET image = 'openclaw/agent:latest' WHERE image IS NULL")

    # Make image non-nullable after back-fill
    op.alter_column("agents", "image", nullable=False)

    # ── 3. Create templates table ─────────────────────────────────────────────
    op.create_table(
        "templates",
        sa.Column("name", sa.String(50), primary_key=True),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("image", sa.String(200), nullable=False),
        sa.Column(
            "default_resources",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("default_mode", sa.String(20), nullable=False, server_default="isolated"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # ── 4. Seed templates ─────────────────────────────────────────────────────
    op.execute("""
        INSERT INTO templates (name, display_name, description, image, default_resources, default_mode)
        VALUES
        (
            'openclaw',
            'OpenClaw Agent',
            'Full OpenClaw instance running in Docker with isolated workspace. All agent intelligence (memory, sessions, tools) is handled by OpenClaw natively.',
            'openclaw/agent:latest',
            '{"memory": "1Gi", "cpu": "0.5"}'::jsonb,
            'isolated'
        ),
        (
            'claude-code',
            'Claude Code Agent',
            'Claude Code CLI agent deployed via ollama launch claude. Code-focused agent with collaborative network access.',
            'ollama/claude:latest',
            '{"memory": "4Gi", "cpu": "1.0"}'::jsonb,
            'collaborative'
        )
        ON CONFLICT (name) DO NOTHING
    """)


def downgrade() -> None:
    # Drop templates table
    op.drop_table("templates")

    # Revert agents columns
    op.drop_column("agents", "resources")
    op.drop_column("agents", "container_url")
    op.drop_column("agents", "image")

    op.alter_column("agents", "template", new_column_name="template_name",
                    existing_type=sa.String(50), type_=sa.String(100))

    op.add_column("agents", sa.Column("metadata", postgresql.JSONB(), nullable=True,
                                      server_default=sa.text("'{}'::jsonb")))
    op.add_column("agents", sa.Column("task_count", sa.Integer(), nullable=False,
                                      server_default="0"))
    op.add_column("agents", sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agents", sa.Column("config_override", postgresql.JSONB(), nullable=True,
                                      server_default=sa.text("'{}'::jsonb")))
    op.add_column("agents", sa.Column("persistence", sa.String(20), nullable=False,
                                      server_default="stateful"))
    op.add_column("agents", sa.Column("quotas", postgresql.JSONB(), nullable=True,
                                      server_default=sa.text("'{}'::jsonb")))
    op.add_column("agents", sa.Column("version", sa.Integer(), nullable=False,
                                      server_default="1"))
    op.add_column("agents", sa.Column("template_version", sa.String(20), nullable=True))
    # Note: dropped tables (agent_versions, pipelines, etc.) are NOT recreated here
    # as a full downgrade would require data restoration.
