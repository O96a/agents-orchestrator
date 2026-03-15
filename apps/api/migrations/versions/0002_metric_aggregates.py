"""Create metric_aggregates table.

Revision ID: 0002_metric_aggregates
Revises: 0001_initial
Create Date: 2026-03-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0002_metric_aggregates"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "metric_aggregates",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("bucket_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cpu_avg_pct", sa.Float, nullable=False),
        sa.Column("ram_used_gb", sa.Float, nullable=False),
        sa.Column("disk_free_gb", sa.Float, nullable=False),
        sa.Column("net_sent_mbs", sa.Float, nullable=False),
        sa.Column("net_recv_mbs", sa.Float, nullable=False),
        sa.Column("agents_running", sa.Integer, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
    )
    op.create_index("idx_metric_aggregates_bucket", "metric_aggregates", ["bucket_time"])


def downgrade() -> None:
    op.drop_index("idx_metric_aggregates_bucket", table_name="metric_aggregates")
    op.drop_table("metric_aggregates")
