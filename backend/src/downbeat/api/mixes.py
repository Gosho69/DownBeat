"""Mix two tracks, and find songs that go well with a track."""

import shutil
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi import Path as InPath
from fastapi.responses import FileResponse
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, defer

from downbeat.analysis import Analysis, load
from downbeat.api.deps import CurrentUser, Db, VisibleMix, VisibleTrack, existing, find_track, sound
from downbeat.api.schemas import MAX_ID, MatchOut, MixIn, MixOut, MixSummaryOut, TrackOut
from downbeat.api.tracks import MIN_FREE_BYTES
from downbeat.core.files import analysis_path, mix_folder
from downbeat.core.settings import settings
from downbeat.db.models import Mix, Track, User
from downbeat.mixing.fit import match_problems, song_fit
from downbeat.mixing.variants import MIN_BARS, VARIANTS
from downbeat.worker.queue import enqueue_mix

router = APIRouter(tags=["mixes"])

MAX_WAITING = 5  # per user, because one worker makes the mixes of everyone


@router.post("/mixes", status_code=202)
def create_mix(body: MixIn, db: Db, user: CurrentUser) -> MixOut:
    """Queue five mixes from A into B. Poll GET /mixes/{id} for the status."""
    if body.a_id == body.b_id:
        raise HTTPException(400, "Choose two different tracks")
    a, b = find_track(db, user, body.a_id), find_track(db, user, body.b_id)
    for track in (a, b):
        check_mixable(track)
    check_disk()
    # Locks the user's row until the commit, so parallel requests are counted one after another.
    db.refresh(user, with_for_update=True)
    check_waiting(db, user)
    mix = Mix(user_id=user.id, a_id=a.id, b_id=b.id)
    db.add(mix)
    db.commit()  # before queueing, or the worker could look for a mix that isn't there yet
    try:
        enqueue_mix(mix.id)
    except RedisError:  # don't keep a mix that will never be made
        db.refresh(user, with_for_update=True)  # put_tracks could be putting it into a set
        db.delete(mix)
        db.commit()
        raise
    return mix


def check_mixable(track: Track) -> None:
    """Refuse a song that the mixer can't use, before a mix is queued that can only fail."""
    if track.status != "ready":
        raise HTTPException(409, f"{track.title} is not analysed yet")
    bars = len(read_analysis(track.id).bars) if analysis_path(track.id).exists() else MIN_BARS
    if bars < MIN_BARS:
        raise HTTPException(
            409, f"{track.title} is too short to mix: it has {bars} bars and needs {MIN_BARS}"
        )


def check_disk() -> None:
    if shutil.disk_usage(settings.data_dir).free < MIN_FREE_BYTES:
        raise HTTPException(507, "There is no space left for new mixes")


def check_waiting(db: Session, user: User) -> None:
    """Lock the user's row before calling this. Sets use it too."""
    unfinished = Mix.user_id == user.id, Mix.status.in_(("queued", "mixing"))
    if db.scalar(select(func.count(Mix.id)).where(*unfinished)) >= MAX_WAITING:
        raise HTTPException(429, "Wait until one of your other mixes is ready")


@router.get("/mixes")
def list_mixes(
    db: Db,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
) -> list[MixSummaryOut]:
    """The user's own mixes, newest first."""
    query = select(Mix).options(defer(Mix.plans)).where(Mix.user_id == user.id)
    return db.scalars(query.order_by(Mix.id.desc()).limit(limit).offset(offset)).all()


@router.get("/mixes/{mix_id}")
def get_mix(mix: VisibleMix) -> MixOut:
    return mix


@router.get("/mixes/{mix_id}/audio/{number}", response_class=FileResponse)
def get_mix_audio(
    mix: VisibleMix, number: Annotated[int, InPath(ge=1, le=VARIANTS)]
) -> FileResponse:
    """The sound of one plan. 1 is the first plan in the list."""
    if mix.status != "ready":
        raise HTTPException(409, "This mix is not ready yet")
    if number > len(mix.plans):
        raise HTTPException(404, "Mix not found")
    technique = mix.plans[number - 1]["technique"]
    return sound(mix_folder(mix.id) / f"{number}-{technique}.mp3")


@router.get("/tracks/{track_id}/matches")
def list_matches(
    track: VisibleTrack,
    db: Db,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[MatchOut]:
    """Songs that go well after this one, the best first."""
    if track.status != "ready":
        raise HTTPException(409, "This track is not analysed yet")
    existing(analysis_path(track.id))
    a = read_analysis(track.id)
    others = db.scalars(
        select(Track).where(
            Track.status == "ready",
            Track.id != track.id,
            or_(Track.owner_id == user.id, Track.owner_id.is_(None)),
        )
    ).all()
    db.close()  # gives the connection back, because comparing the songs is slow
    found = []
    for other in others:
        if not analysis_path(other.id).exists():
            continue  # one missing file must not break the list for everyone
        b = read_analysis(other.id)
        if min(len(a.bars), len(b.bars)) < MIN_BARS:
            continue  # the mixer refuses songs this short
        if not match_problems(a, b):
            found.append((song_fit(a, b).score, other))
    found.sort(key=lambda f: -f[0])
    return [
        MatchOut(track=TrackOut.model_validate(t), fit=round(score, 3))
        for score, t in found[:limit]
    ]


def read_analysis(track_id: int) -> Analysis:
    path = analysis_path(track_id)
    return _read(path, path.stat().st_mtime_ns)


@lru_cache(maxsize=1000)
def _read(path: Path, changed: int) -> Analysis:
    """Kept in memory, because one search compares the whole library. A new file has a new
    time of change, so it is read again."""
    return load(path)
