"""Endpoints for admins. Make an account admin with: uv run downbeat make-admin <email>"""

from fastapi import APIRouter, Depends
from sqlalchemy import select

from downbeat.api.deps import Db, VisibleTrack, require_admin
from downbeat.api.schemas import TrackOut
from downbeat.db.models import Track
from downbeat.worker.queue import enqueue_analysis

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/jobs")
def list_jobs(db: Db) -> list[TrackOut]:
    """Every track that is waiting, being analysed or failed, newest first."""
    query = select(Track).where(Track.status != "ready").order_by(Track.id.desc())
    return db.scalars(query).all()


@router.post("/tracks/{track_id}/reanalyse", status_code=202)
def reanalyse(track: VisibleTrack, db: Db) -> TrackOut:
    track.status = "queued"
    track.error = None
    db.commit()
    enqueue_analysis(track.id)
    return track
