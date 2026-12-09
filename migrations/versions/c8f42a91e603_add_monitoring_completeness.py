"""Add persistent monitoring completeness.

Revision ID: c8f42a91e603
Revises: bde1e1719d76
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c8f42a91e603"
down_revision: Union[str, Sequence[str], None] = "bde1e1719d76"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "monitoring_snapshots",
        sa.Column(
            "has_completeness",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    op.create_table(
        "monitoring_evaluation_evidence",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("snapshot_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("metric", sa.String(128), nullable=False),
        sa.Column("underlying_symbol", sa.String(32), nullable=False),
        sa.Column("position_id", sa.String(128), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("diagnostic", sa.Text(), nullable=True),
        sa.Column(
            "condition_cleared",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["monitoring_snapshots.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "snapshot_id",
            "category",
            "metric",
            "underlying_symbol",
            "position_id",
            name="uq_monitoring_evidence_identity",
        ),
        sa.CheckConstraint(
            "state IN ('evaluated', 'unavailable', 'not_evaluated')",
            name="ck_monitoring_evidence_state",
        ),
        sa.CheckConstraint(
            "length(trim(metric)) > 0",
            name="ck_monitoring_evidence_metric",
        ),
        sa.CheckConstraint(
            "position_id = '' OR underlying_symbol != ''",
            name="ck_monitoring_evidence_scope",
        ),
        sa.CheckConstraint(
            "underlying_symbol = '' OR "
            "length(trim(underlying_symbol)) > 0",
            name="ck_monitoring_evidence_symbol",
        ),
        sa.CheckConstraint(
            "position_id = '' OR length(trim(position_id)) > 0",
            name="ck_monitoring_evidence_position",
        ),
        sa.CheckConstraint(
            "diagnostic IS NULL OR length(trim(diagnostic)) > 0",
            name="ck_monitoring_evidence_diagnostic",
        ),
        sa.CheckConstraint(
            "state != 'unavailable' OR diagnostic IS NOT NULL",
            name="ck_monitoring_evidence_unavailable",
        ),
        sa.CheckConstraint(
            "NOT condition_cleared OR "
            "(state = 'evaluated' AND diagnostic IS NOT NULL)",
            name="ck_monitoring_evidence_clearance",
        ),
    )


def downgrade() -> None:
    op.drop_table("monitoring_evaluation_evidence")

    op.drop_column(
        "monitoring_snapshots",
        "has_completeness",
    )
