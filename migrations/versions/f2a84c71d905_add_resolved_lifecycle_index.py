"""Add resolved lifecycle identity lookup index.

Revision ID: f2a84c71d905
Revises: e7b31d94a602
"""

from alembic import op
import sqlalchemy as sa


revision = "f2a84c71d905"
down_revision = "e7b31d94a602"
branch_labels = None
depends_on = None


INDEX_NAME = (
    "ix_portfolio_alert_lifecycle_resolved_identity"
)

TABLE_NAME = "portfolio_alert_lifecycle"


def upgrade() -> None:
    op.create_index(
        INDEX_NAME,
        TABLE_NAME,
        [
            "category",
            "metric",
            "underlying_symbol",
            "position_id",
            "resolved_at",
        ],
        unique=False,
        sqlite_where=sa.text("resolved_at IS NOT NULL"),
        postgresql_where=sa.text("resolved_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        INDEX_NAME,
        table_name=TABLE_NAME,
    )
