"""Discover new library tracks, like or pass them, and the inbox of liked tracks.

The phone sends an action again when it never saw the answer, so every PUT and DELETE here and
in crates.py can arrive twice without harm.
"""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import Select, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from downbeat.api.deps import CurrentUser, Db, Id, UsableTrack
from downbeat.api.schemas import SwipeIn, TrackOut
from downbeat.db.models import Crate, CrateTrack, Swipe, Track, TrackEmbedding, User
from downbeat.recs.taste import taste_of

router = APIRouter(tags=["discover"])

RANDOM_EVERY = 5


@router.get("/discover")
def discover(
    db: Db, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> list[TrackOut]:
    """Library tracks this user has not decided on and has in no crate.

    The songs closest to the user's taste come first, but every fifth one is random, so the user
    also hears other styles. All are random as long as the user likes nothing.
    """
    decided = select(Swipe.track_id).where(Swipe.user_id == user.id)
    new = select(Track).where(
        Track.owner_id.is_(None),
        Track.status == "ready",
        Track.id.not_in(decided),
        Track.id.not_in(in_crates(user)),
    )
    # Comparing and shuffling the whole library is fine for a few hundred tracks.
    tracks = []
    taste = taste_of(db, user)
    if taste is not None:
        distance = TrackEmbedding.embedding.cosine_distance(taste)
        closest = new.join(TrackEmbedding, TrackEmbedding.track_id == Track.id).order_by(distance)
        tracks = list(db.scalars(closest.limit(limit - limit // RANDOM_EVERY)))
    others = new.where(Track.id.not_in([track.id for track in tracks])).order_by(func.random())
    for i, track in enumerate(db.scalars(others.limit(limit - len(tracks)))):
        tracks.insert(i * RANDOM_EVERY + RANDOM_EVERY - 1, track)
    return tracks


@router.put("/swipes/{track_id}", status_code=204)
def put_swipe(body: SwipeIn, track: UsableTrack, db: Db, user: CurrentUser) -> None:
    """Like or pass a track. A new decision replaces the old one."""
    swipe = insert(Swipe).values(user_id=user.id, track_id=track.id, liked=body.liked)
    db.execute(
        swipe.on_conflict_do_update(
            index_elements=[Swipe.user_id, Swipe.track_id],
            set_={"liked": swipe.excluded.liked, "decided_at": func.clock_timestamp()},
            # The same decision sent again must not move the track to the end of the inbox.
            where=Swipe.liked != swipe.excluded.liked,
        )
    )
    db.commit()


@router.delete("/swipes/{track_id}", status_code=204)
def delete_swipe(track_id: Id, db: Db, user: CurrentUser) -> None:
    """Undo a decision."""
    db.execute(delete(Swipe).where(Swipe.user_id == user.id, Swipe.track_id == track_id))
    db.commit()


@router.get("/inbox")
def inbox(db: Db, user: CurrentUser) -> list[TrackOut]:
    """Liked tracks that are in none of the user's crates, the oldest decision first."""
    query = (
        select(Track)
        .join(Swipe, Swipe.track_id == Track.id)
        .where(Swipe.user_id == user.id, Swipe.liked, Track.id.not_in(in_crates(user)))
    )
    return db.scalars(query.order_by(Swipe.decided_at)).all()


def in_crates(user: User) -> Select:
    """The ids of all tracks in this user's crates, to use inside another query."""
    return select(CrateTrack.track_id).join(Crate).where(Crate.user_id == user.id)
