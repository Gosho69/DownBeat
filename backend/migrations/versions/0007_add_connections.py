"""Add connections and the ISRC of tracks"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "connections",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("service", sa.String(length=20), nullable=False),
        sa.Column("account", sa.String(length=200), nullable=False),
        sa.Column("tokens", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint("service IN ('spotify', 'tidal')", name="connections_service_check"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "service"),
    )
    op.execute("ALTER TABLE connections ENABLE ROW LEVEL SECURITY")  # see migration 0001
    op.add_column("tracks", sa.Column("isrc", sa.String(length=12), nullable=True))


def downgrade() -> None:
    op.drop_column("tracks", "isrc")
    op.drop_table("connections")
