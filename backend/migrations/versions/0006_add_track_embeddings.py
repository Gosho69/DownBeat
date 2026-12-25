"""Add track embeddings"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0006"
down_revision = "0004"  # 0005 is on the branch set-builder
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")  # on Supabase it is already on
    op.create_table(
        "track_embeddings",
        sa.Column("track_id", sa.Integer(), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=False),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("track_id"),
    )
    op.execute("ALTER TABLE track_embeddings ENABLE ROW LEVEL SECURITY")  # see migration 0001


def downgrade() -> None:
    op.drop_table("track_embeddings")
