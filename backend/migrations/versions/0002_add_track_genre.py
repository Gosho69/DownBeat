"""Add the genre of a track"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tracks", sa.Column("genre", sa.String(length=20), nullable=True))
    op.create_check_constraint(
        "tracks_genre_check", "tracks", "genre IN ('edm', 'pop', 'hiphop', 'rnb', 'latin')"
    )


def downgrade() -> None:
    op.drop_column("tracks", "genre")  # takes its check with it
