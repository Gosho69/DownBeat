"""Upload, list and read tracks."""

import json
import shutil
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select

from downbeat.analysis.audio import MAX_BYTES
from downbeat.api.deps import CurrentUser, Db, VisibleTrack, existing
from downbeat.api.schemas import MAX_ID, AnalysisOut, Genre, TrackOut
from downbeat.core.files import UPLOADS, analysis_path, data_path, preview_path
from downbeat.db.models import Track
from downbeat.worker.queue import enqueue_analysis

router = APIRouter(prefix="/tracks", tags=["tracks"])

EXTENSIONS = {".mp3", ".wav", ".flac", ".aiff", ".aif", ".m4a", ".aac", ".ogg"}

MAX_WAITING = 20  # per user, because one worker analyses the tracks of everyone
MIN_FREE_BYTES = 2 * 2**30  # the database, Redis and the mixes need some of the disk too

NO_NUL = r"^[^\x00]*$"  # Postgres can't store this character in a text

# Shows a file picker for the upload in /docs.
RAW_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


async def save_upload(
    request: Request,
    db: Db,
    user: CurrentUser,  # checked first, so guests can't fill the disk
    filename: Annotated[str, Query(min_length=1, max_length=255, pattern=NO_NUL)],
    title: Annotated[str | None, Query(min_length=1, max_length=200, pattern=NO_NUL)] = None,
    artist: Annotated[str | None, Query(min_length=1, max_length=200, pattern=NO_NUL)] = None,
    genre: Genre | None = None,
) -> Track:
    """Write the request body to data/uploads/ and return the new track, not yet in the database.

    All parameters are here and not in upload_track, so a wrong one is refused before the file
    is written.

    The body is the file itself, not a form. FastAPI would store a whole form before calling
    us, while here we count the bytes as they arrive and stop at the limit.
    """
    extension = Path(filename).suffix.lower()
    if extension not in EXTENSIONS:
        raise HTTPException(400, f"Use one of these formats: {', '.join(sorted(EXTENSIONS))}")
    # A random name: the user's file name is never used as a path on our disk.
    audio_path = f"{UPLOADS}/{uuid4().hex}{extension}"
    path = data_path(audio_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    track = Track(
        owner_id=user.id,
        title=title or Path(filename).stem[:200],
        artist=artist,
        genre=genre,
        source="upload",
        audio_path=audio_path,
    )
    db.commit()  # gives the database connection back, because a slow upload can take minutes
    size = 0
    try:
        with path.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, f"The file is larger than {MAX_BYTES // 2**20} MB")
                # Before every part, because other uploads fill the disk at the same time.
                if shutil.disk_usage(path.parent).free < MIN_FREE_BYTES:
                    raise HTTPException(507, "There is no space left for new songs")
                f.write(chunk)
        if size == 0:
            raise HTTPException(400, "The file is empty")
    except BaseException:  # also when the client disconnects halfway
        path.unlink(missing_ok=True)
        raise
    return track


# save_upload has its own lower limit, with a message that says how large a file may be.
@router.post("", status_code=202, openapi_extra=RAW_BODY, max_body_size=2 * MAX_BYTES)
def upload_track(
    db: Db, user: CurrentUser, track: Annotated[Track, Depends(save_upload)]
) -> TrackOut:
    """Store an uploaded file and queue its analysis. Poll GET /tracks/{id} for the status."""
    path = data_path(track.audio_path)
    try:
        # Locks the user's row until the commit, so parallel requests are counted one by one.
        db.refresh(user, with_for_update=True)
        unfinished = Track.owner_id == user.id, Track.status.in_(("queued", "analysing"))
        if db.scalar(select(func.count(Track.id)).where(*unfinished)) >= MAX_WAITING:
            raise HTTPException(429, "Wait until one of your other songs is analysed")
        db.add(track)
        db.flush()  # gives the track its id
        track_id = track.id
        db.commit()  # before queueing, or the worker could look for a track that isn't there yet
    except Exception:  # also when the database is down: nobody could find this file again
        path.unlink(missing_ok=True)
        raise
    try:
        enqueue_analysis(track_id)
    except RedisError:  # don't keep a track that will never be analysed
        db.delete(track)
        db.commit()
        path.unlink(missing_ok=True)  # last: a track that is still there needs its file
        raise
    return track


@router.get("")
def list_tracks(
    db: Db,
    user: CurrentUser,
    q: Annotated[str | None, Query(max_length=200, pattern=NO_NUL)] = None,
    mine: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
) -> list[TrackOut]:
    """The user's own tracks and the library, newest first. `q` searches title and artist.

    `mine` leaves out the library, or a few uploads would be lost between 400 library tracks.
    """
    visible = Track.owner_id == user.id
    if not mine:
        visible = or_(visible, Track.owner_id.is_(None))
    query = select(Track).where(visible)
    if q:
        query = query.where(
            or_(
                Track.title.icontains(q, autoescape=True),
                Track.artist.icontains(q, autoescape=True),
            )
        )
    return db.scalars(query.order_by(Track.id.desc()).limit(limit).offset(offset)).all()


@router.get("/{track_id}")
def get_track(track: VisibleTrack) -> TrackOut:
    return track


@router.get("/{track_id}/analysis")
def get_analysis(track: VisibleTrack) -> AnalysisOut:
    """The parts of the analysis file that the apps draw: bars, sections, levels and key."""
    if track.status != "ready":
        raise HTTPException(409, "This track is not analysed yet")
    return json.loads(existing(analysis_path(track.id)).read_text())


@router.get("/{track_id}/audio", response_class=FileResponse)
def get_audio(track: VisibleTrack) -> FileResponse:
    """The audio file. FileResponse answers Range requests, so a player can jump around."""
    return FileResponse(existing(data_path(track.audio_path)))


@router.get("/{track_id}/preview", response_class=FileResponse)
def get_preview(track: VisibleTrack) -> FileResponse:
    """30 seconds from the best part of the track."""
    if track.status != "ready":
        raise HTTPException(409, "This track has no preview yet")
    return FileResponse(existing(preview_path(track.id)))
