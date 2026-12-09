"""Add historical alert observation provenance.

Revision ID: e7b31d94a602
Revises: c8f42a91e603
"""

from alembic import op
import sqlalchemy as sa


revision = "e7b31d94a602"
down_revision = "c8f42a91e603"
branch_labels = None
depends_on = None


def _preserved_table_args() -> tuple:
    """Preserve the original unnamed CHECK during SQLite recreation."""
    if op.get_context().dialect.name == "sqlite":
        return (
            sa.CheckConstraint(
                "previous_snapshot_id != current_snapshot_id"
            ),
        )

    return ()


def upgrade() -> None:
    with op.batch_alter_table(
        "portfolio_alert_changes",
        table_args=_preserved_table_args(),
    ) as batch_op:
        batch_op.add_column(
            sa.Column(
                "previous_observation_snapshot_id",
                sa.Integer(),
                nullable=True,
            )
        )

        batch_op.create_foreign_key(
            "fk_alert_change_previous_observation",
            "monitoring_snapshots",
            ["previous_observation_snapshot_id"],
            ["id"],
            ondelete="RESTRICT",
        )

        batch_op.create_index(
            "ix_portfolio_alert_changes_previous_observation",
            ["previous_observation_snapshot_id"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table(
        "portfolio_alert_changes",
        table_args=_preserved_table_args(),
    ) as batch_op:
        batch_op.drop_index(
            "ix_portfolio_alert_changes_previous_observation"
        )

        batch_op.drop_constraint(
            "fk_alert_change_previous_observation",
            type_="foreignkey",
        )

        batch_op.drop_column(
            "previous_observation_snapshot_id"
        )
