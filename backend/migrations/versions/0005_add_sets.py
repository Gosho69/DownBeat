"""Add sets"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("duration_s", sa.Double(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'queued', 'rendering', 'ready', 'failed')",
            name="sets_status_check",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sets_user_id", "sets", ["user_id"])
    op.create_table(
        "set_tracks",
        sa.Column("set_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("track_id", sa.Integer(), nullable=False),
        sa.Column("mix_id", sa.Integer(), nullable=True),
        sa.Column("choice", sa.Integer(), nullable=True),
        sa.Column("start_s", sa.Double(), nullable=True),
        sa.CheckConstraint("choice BETWEEN 1 AND 5", name="set_tracks_choice_check"),
        sa.ForeignKeyConstraint(["set_id"], ["sets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["mix_id"], ["mixes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("set_id", "position"),
    )
    op.create_index("ix_set_tracks_track_id", "set_tracks", ["track_id"])
    op.create_index("ix_set_tracks_mix_id", "set_tracks", ["mix_id"])
    for table in ("sets", "set_tracks"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")  # see migration 0001


def downgrade() -> None:
    op.drop_table("set_tracks")
    op.drop_table("sets")
