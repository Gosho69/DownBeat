"""Crates: the user's own named lists of tracks.

Every PUT and DELETE can arrive twice without harm, see discover.py. That is why the limits
answer 409 and not 429: the phone tries again after a 429, but a full crate stays full.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from downbeat.api.deps import CurrentUser, Db, Id, UsableTrack
from downbeat.api.schemas import CrateIn, CrateOut
from downbeat.db.models import Crate, CrateTrack

router = APIRouter(prefix="/crates", tags=["crates"])

# GET /crates sends everything at once, about 3 MB when all crates are full.
MAX_CRATES = 50  # per user
MAX_TRACKS = 200  # per crate


@router.get("")
def list_crates(db: Db, user: CurrentUser) -> list[CrateOut]:
    """The user's crates, oldest first, with their tracks in the order they were added."""
    query = select(Crate).where(Crate.user_id == user.id).order_by(Crate.created_at)
    return db.scalars(query).all()


@router.put("/{crate_id}", status_code=204)
def put_crate(crate_id: UUID, body: CrateIn, db: Db, user: CurrentUser) -> None:
    """Create a crate, or rename it when it exists."""
    # Locks the user's row until the commit, so parallel requests are counted one by one.
    db.refresh(user, with_for_update=True)
    crate = insert(Crate).values(id=crate_id, user_id=user.id, name=body.name)
    saved = db.scalar(
        crate.on_conflict_do_update(
            index_elements=[Crate.id],
            set_={"name": crate.excluded.name},
            where=Crate.user_id == user.id,
        ).returning(Crate.id)
    )
    if saved is None:  # the id exists, but the crate is someone else's
        raise HTTPException(404, "Crate not found")
    # Counted after saving, so renaming still works at the limit. Without a commit nothing stays.
    if db.scalar(select(func.count(Crate.id)).where(Crate.user_id == user.id)) > MAX_CRATES:
        raise HTTPException(409, f"You can have at most {MAX_CRATES} crates")
    db.commit()


@router.delete("/{crate_id}", status_code=204)
def delete_crate(crate_id: UUID, db: Db, user: CurrentUser) -> None:
    """Delete a crate. The tracks stay, and the liked ones are back in the inbox."""
    db.execute(delete(Crate).where(Crate.id == crate_id, Crate.user_id == user.id))
    db.commit()


@router.put("/{crate_id}/tracks/{track_id}", status_code=204)
def add_track(crate_id: UUID, track: UsableTrack, db: Db, user: CurrentUser) -> None:
    """Put a track into a crate. It doesn't have to be liked."""
    # Locks the crate until the commit, for the count below and so nobody deletes it meanwhile.
    own_crate = select(Crate.id).where(Crate.id == crate_id, Crate.user_id == user.id)
    if db.scalar(own_crate.with_for_update()) is None:
        raise HTTPException(404, "Crate not found")
    added = insert(CrateTrack).values(crate_id=crate_id, track_id=track.id)
    db.execute(added.on_conflict_do_nothing())
    in_crate = select(func.count(CrateTrack.track_id)).where(CrateTrack.crate_id == crate_id)
    if db.scalar(in_crate) > MAX_TRACKS:
        raise HTTPException(409, f"A crate can hold at most {MAX_TRACKS} tracks")
    db.commit()


@router.delete("/{crate_id}/tracks/{track_id}", status_code=204)
def remove_track(crate_id: UUID, track_id: Id, db: Db, user: CurrentUser) -> None:
    own_crate = select(Crate.id).where(Crate.id == crate_id, Crate.user_id == user.id)
    db.execute(
        delete(CrateTrack).where(
            CrateTrack.crate_id.in_(own_crate), CrateTrack.track_id == track_id
        )
    )
    db.commit()
