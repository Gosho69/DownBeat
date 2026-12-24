"""Database tables. After a change here, create a migration (see README, Database).

Beats, bars and the rest of the analysis stay in one JSON file per track under data/. The
database only keeps what the app searches and shows in lists.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name="users_role_check"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)  # always lower case
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20), server_default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Track(Base):
    __tablename__ = "tracks"
    __table_args__ = (
        CheckConstraint("source IN ('jamendo', 'upload')", name="tracks_source_check"),
        CheckConstraint(
            "status IN ('queued', 'analysing', 'ready', 'failed')", name="tracks_status_check"
        ),
        CheckConstraint(
            "genre IN ('edm', 'pop', 'hiphop', 'rnb', 'latin')", name="tracks_genre_check"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # No owner means a library track, which every user can see.
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    artist: Mapped[str | None] = mapped_column(String(200))
    genre: Mapped[str | None] = mapped_column(String(20))  # helps to find the right tempo
    source: Mapped[str] = mapped_column(String(20))
    license: Mapped[str | None] = mapped_column(Text)
    audio_path: Mapped[str] = mapped_column(Text)  # relative to data/
    status: Mapped[str] = mapped_column(String(20), server_default="queued")
    error: Mapped[str | None] = mapped_column(Text)  # why the analysis failed

    # Filled in by the analysis.
    duration_s: Mapped[float | None]
    bpm: Mapped[float | None]
    key_camelot: Mapped[str | None] = mapped_column(String(3))
    key_conf: Mapped[float | None]
    lufs: Mapped[float | None]

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
