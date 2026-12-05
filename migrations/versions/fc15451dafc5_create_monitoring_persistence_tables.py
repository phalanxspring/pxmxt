
"""Create monitoring persistence tables

Revision ID: fc15451dafc5
Revises:
Create Date: 2026-12-04 14:39:19.388258

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.database.types import UTCDateTime


# revision identifiers, used by Alembic.
revision: str = "fc15451dafc5"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create monitoring persistence tables."""

    op.create_table(
        "monitoring_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("evaluated_at", UTCDateTime(), nullable=False),
        sa.Column("alert_count", sa.Integer(), nullable=False),
        sa.Column("critical_count", sa.Integer(), nullable=False),
        sa.Column("warning_count", sa.Integer(), nullable=False),
        sa.Column("info_count", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "alert_count = critical_count + warning_count + info_count"
        ),
        sa.CheckConstraint("alert_count >= 0"),
        sa.CheckConstraint("critical_count >= 0"),
        sa.CheckConstraint("info_count >= 0"),
        sa.CheckConstraint("warning_count >= 0"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_monitoring_snapshots_evaluated_at",
        "monitoring_snapshots",
        ["evaluated_at"],
        unique=False,
    )

    op.create_table(
        "portfolio_alert_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("previous_snapshot_id", sa.Integer(), nullable=False),
        sa.Column("current_snapshot_id", sa.Integer(), nullable=False),
        sa.Column("change_type", sa.String(length=32), nullable=False),
        sa.Column(
            "alert_key",
            sa.JSON().with_variant(
                postgresql.JSONB(astext_type=sa.Text()),
                "postgresql",
            ),
            nullable=False,
        ),
        sa.Column("message", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "previous_snapshot_id != current_snapshot_id"
        ),
        sa.ForeignKeyConstraint(
            ["current_snapshot_id"],
            ["monitoring_snapshots.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["previous_snapshot_id"],
            ["monitoring_snapshots.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "previous_snapshot_id",
            "current_snapshot_id",
            "alert_key",
            name="uq_portfolio_alert_change",
        ),
    )

    op.create_index(
        "ix_portfolio_alert_changes_current",
        "portfolio_alert_changes",
        ["current_snapshot_id"],
        unique=False,
    )

    op.create_table(
        "portfolio_alerts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("snapshot_id", sa.Integer(), nullable=False),
        sa.Column("alert_id", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("metric", sa.String(length=128), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("observed_value", sa.Float(), nullable=True),
        sa.Column("threshold_value", sa.Float(), nullable=True),
        sa.Column("underlying_symbol", sa.String(length=32), nullable=True),
        sa.Column("position_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["monitoring_snapshots.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "snapshot_id",
            "alert_id",
            name="uq_portfolio_alert_snapshot_alert",
        ),
    )

    op.create_index(
        "ix_portfolio_alerts_metric",
        "portfolio_alerts",
        ["metric"],
        unique=False,
    )

    op.create_index(
        "ix_portfolio_alerts_snapshot_id",
        "portfolio_alerts",
        ["snapshot_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop monitoring persistence tables."""

    op.drop_index(
        "ix_portfolio_alerts_snapshot_id",
        table_name="portfolio_alerts",
    )
    op.drop_index(
        "ix_portfolio_alerts_metric",
        table_name="portfolio_alerts",
    )
    op.drop_table("portfolio_alerts")

    op.drop_index(
        "ix_portfolio_alert_changes_current",
        table_name="portfolio_alert_changes",
    )
    op.drop_table("portfolio_alert_changes")

    op.drop_index(
        "ix_monitoring_snapshots_evaluated_at",
        table_name="monitoring_snapshots",
    )
    op.drop_table("monitoring_snapshots")
