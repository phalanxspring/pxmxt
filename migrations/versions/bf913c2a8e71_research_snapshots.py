"""Store per-owner account, research and assessment snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "bf913c2a8e71"
down_revision = "f2a84c71d905"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "research_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("series", sa.String(100), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.UniqueConstraint("owner", "kind", "series", "observed_at",
                            name="uq_research_series_instant"),
    )


def downgrade():
    op.drop_table("research_snapshots")
