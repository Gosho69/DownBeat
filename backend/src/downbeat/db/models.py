"""Database tables. After a change here, create a migration (see README, Database).

Beats, bars and the rest of the analysis stay in one JSON file per track under data/. The
database only keeps what the app searches and shows in lists.
"""

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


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
    isrc: Mapped[str | None] = mapped_column(String(12))  # number of the recording, from the tags
    status: Mapped[str] = mapped_column(String(20), server_default="queued")
    error: Mapped[str | None] = mapped_column(Text)  # why the analysis failed

    # Filled in by the analysis.
    duration_s: Mapped[float | None]
    bpm: Mapped[float | None]
    key_camelot: Mapped[str | None] = mapped_column(String(3))
    key_conf: Mapped[float | None]
    lufs: Mapped[float | None]

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Mix(Base):
    """Five ways to mix from track A into track B, asked for by one user."""

    __tablename__ = "mixes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'mixing', 'ready', 'failed')", name="mixes_status_check"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    a_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"))
    b_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(20), server_default="queued")
    error: Mapped[str | None] = mapped_column(Text)

    # Filled in by the job. The plans are only read as a whole, so they stay one JSON value.
    problems: Mapped[list | None] = mapped_column(JSONB)  # why the songs don't fit, in words
    plans: Mapped[list | None] = mapped_column(JSONB)  # five MixPlans, the best one first

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    a: Mapped[Track] = relationship(foreign_keys=a_id, lazy="joined", innerjoin=True)
    b: Mapped[Track] = relationship(foreign_keys=b_id, lazy="joined", innerjoin=True)


# clock_timestamp() instead of now() in the tables below. now() is the moment the transaction
# began, so a request that waited for a lock would be sorted before the one it waited for.


class Crate(Base):
    """A named list of tracks. The app chooses the id, so it can make a crate while offline."""

    __tablename__ = "crates"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )

    # "selectin": one extra query for the tracks of all crates together, not one per crate.
    # Only for reading, api/crates.py writes to crate_tracks itself.
    tracks: Mapped[list[Track]] = relationship(
        secondary="crate_tracks", order_by="CrateTrack.added_at", lazy="selectin", viewonly=True
    )


class CrateTrack(Base):
    """A track in a crate. A track can be in several crates."""

    __tablename__ = "crate_tracks"

    crate_id: Mapped[UUID] = mapped_column(
        ForeignKey("crates.id", ondelete="CASCADE"), primary_key=True
    )
    # The primary keys here and in swipes start with the other column. Deleting a track has to
    # find its rows too, so it needs its own index.
    track_id: Mapped[int] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Swipe(Base):
    """What a user decided about a track: like it or pass. One decision per user and track."""

    __tablename__ = "swipes"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    track_id: Mapped[int] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    liked: Mapped[bool]
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class DjSet(Base):
    """Songs in the order one user wants to play them, and the full mix made from them."""

    __tablename__ = "sets"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'queued', 'rendering', 'ready', 'failed')",
            name="sets_status_check",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), server_default="draft")  # of the full mix
    error: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[float | None]  # of the full mix
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SetTrack(Base):
    """A song in a set, and the transition that leads into it from the song before."""

    __tablename__ = "set_tracks"
    __table_args__ = (CheckConstraint("choice BETWEEN 1 AND 5", name="set_tracks_choice_check"),)

    set_id: Mapped[int] = mapped_column(ForeignKey("sets.id", ondelete="CASCADE"), primary_key=True)
    # Only the order counts: when a track is deleted, its number is missing.
    position: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    # Indexes, because deleting a track or a mix has to find its rows here.
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    mix_id: Mapped[int | None] = mapped_column(
        ForeignKey("mixes.id", ondelete="SET NULL"), index=True
    )
    choice: Mapped[int | None]  # number of the plan the user picked, empty = automatic
    start_s: Mapped[float | None]  # when the song is first heard in the full mix


class TrackEmbedding(Base):
    """How a library track sounds, as numbers. Similar songs have similar numbers.

    Written by ml/scripts/embed_library.py. In its own table, so lists of tracks don't load it.
    """

    __tablename__ = "track_embeddings"

    track_id: Mapped[int] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(1024))


class Connection(Base):
    """A user's login at Spotify or TIDAL. Playlists and songs from there are never stored."""

    __tablename__ = "connections"
    __table_args__ = (
        CheckConstraint("service IN ('spotify', 'tidal')", name="connections_service_check"),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    service: Mapped[str] = mapped_column(String(20), primary_key=True)
    account: Mapped[str] = mapped_column(String(200))  # the user's name there
    # Encrypted, see downbeat.core.security. Empty when the user has to log in there again.
    tokens: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
