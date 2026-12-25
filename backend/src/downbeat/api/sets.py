"""Sets: 2 to 10 songs in order, a transition between each two, and one full mix of it all.

A transition is a normal mix (see mixes.py). The set only remembers which mix leads into which
song, and which of its five plans the user picked.

Two requests must never wait for each other's locks. So whoever needs both locks the user first
and the set second.
"""

from itertools import pairwise

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from redis.exceptions import RedisError
from sqlalchemy import delete, func, or_, select, tuple_, update
from sqlalchemy.orm import Session

from downbeat.api.deps import CurrentUser, Db, Id, existing
from downbeat.api.mixes import check_disk, check_waiting
from downbeat.api.schemas import (
    ChoiceIn,
    OptionOut,
    SetIn,
    SetOut,
    SetSummaryOut,
    SetTrackOut,
    SetTracksIn,
    TrackOut,
    TransitionOut,
)
from downbeat.core.files import set_path
from downbeat.db.models import DjSet, Mix, SetTrack, Track, User
from downbeat.db.sets import SetContent, read_set
from downbeat.worker.queue import enqueue_mix, enqueue_set

router = APIRouter(prefix="/sets", tags=["sets"])

MAX_SETS = 50  # per user
MAX_RENDERING = 2  # per user, because one worker makes the full mixes of everyone


@router.get("")
def list_sets(db: Db, user: CurrentUser) -> list[SetSummaryOut]:
    """The user's own sets, newest first."""
    query = (
        select(DjSet, func.count(SetTrack.position))
        .outerjoin(SetTrack, SetTrack.set_id == DjSet.id)
        .where(DjSet.user_id == user.id)
        .group_by(DjSet.id)
        .order_by(DjSet.id.desc())
    )
    return [SetSummaryOut(**summary(dj_set, n)) for dj_set, n in db.execute(query)]


@router.post("", status_code=201)
def create_set(body: SetIn, db: Db, user: CurrentUser) -> SetOut:
    # Locks the user's row until the commit, so parallel requests are counted one by one.
    db.refresh(user, with_for_update=True)
    if db.scalar(select(func.count(DjSet.id)).where(DjSet.user_id == user.id)) >= MAX_SETS:
        raise HTTPException(409, f"You can have at most {MAX_SETS} sets")
    dj_set = DjSet(user_id=user.id, name=body.name)
    db.add(dj_set)
    db.commit()
    return get_set(dj_set.id, db, user)


@router.get("/{set_id}")
def get_set(set_id: Id, db: Db, user: CurrentUser) -> SetOut:
    """The songs, the transitions between them and the state of the full mix."""
    dj_set = find_set(db, user, set_id)
    content = read_set(db, set_id)
    return SetOut(
        **summary(dj_set, len(content.tracks)),
        tracks=[
            SetTrackOut(track=TrackOut.model_validate(track), start_s=row.start_s)
            for row, track in zip(content.rows, content.tracks, strict=True)
        ],
        transitions=[transition(content, i) for i in range(len(content.mixes))],
        problem=content.problem,
    )


@router.patch("/{set_id}")
def rename_set(set_id: Id, body: SetIn, db: Db, user: CurrentUser) -> SetOut:
    """The name isn't part of the full mix, so this works at any time."""
    find_set(db, user, set_id, lock=True).name = body.name
    db.commit()
    return get_set(set_id, db, user)


@router.delete("/{set_id}", status_code=204)
def delete_set(set_id: Id, db: Db, user: CurrentUser) -> None:
    """Delete a set and its full mix. The five mixes of every transition stay in GET /mixes.

    Works at any time. If the full mix is being made, the worker deletes it when it is done.
    """
    dj_set = find_set(db, user, set_id, lock=True)
    set_path(set_id).unlink(missing_ok=True)
    db.delete(dj_set)
    db.commit()


@router.put("/{set_id}/tracks")
def put_tracks(set_id: Id, body: SetTracksIn, db: Db, user: CurrentUser) -> SetOut:
    """Replace the songs and their order. Songs that stay neighbours keep their transition.

    New neighbours get the newest mix that the user already has of them, if there is one.
    """
    # Nobody deletes one of the user's mixes while we look for them, see make_mixes.
    db.refresh(user, with_for_update=True)
    find_changeable_set(db, user, set_id)
    # The same rule as for crates, see usable_track.
    usable = Track.id.in_(body.track_ids), or_(Track.owner_id.is_(None), Track.owner_id == user.id)
    if db.scalar(select(func.count(Track.id)).where(*usable)) < len(body.track_ids):
        raise HTTPException(404, "Track not found")
    content = read_set(db, set_id)
    before = [track.id for track in content.tracks]
    if body.track_ids != before:
        pairs = list(pairwise([None, *body.track_ids]))
        mixes = (
            select(Mix.id, Mix.a_id, Mix.b_id)
            .where(Mix.user_id == user.id, Mix.status != "failed")
            .where(tuple_(Mix.a_id, Mix.b_id).in_(pairs[1:]))
            .order_by(Mix.id)  # a newer mix of the same songs replaces an older one below
        )
        links = {(a, b): {"mix_id": mix_id} for mix_id, a, b in db.execute(mixes)}
        links |= {
            (mix.a_id, mix.b_id): {"mix_id": mix.id, "choice": row.choice}
            for mix, row in zip(content.mixes, content.rows[1:], strict=False)
            if mix
        }
        db.execute(delete(SetTrack).where(SetTrack.set_id == set_id))
        for n, pair in enumerate(pairs):
            link = links.get(pair, {})
            db.add(SetTrack(set_id=set_id, position=n, track_id=pair[1], **link))
        drop_full_mix(db, set_id)
    return get_set(set_id, db, user)


@router.post("/{set_id}/mixes", status_code=202)
def make_mixes(set_id: Id, db: Db, user: CurrentUser) -> SetOut:
    """Queue the transitions that are missing or failed. Poll GET /sets/{id} for the status."""
    db.refresh(user, with_for_update=True)  # for the count in check_waiting
    find_changeable_set(db, user, set_id)
    content = read_set(db, set_id)
    if len(content.tracks) < 2:
        raise HTTPException(409, "Add at least two songs first")
    missing = [i for i, m in enumerate(content.mixes) if m is None or m.status == "failed"]
    if not missing:
        return get_set(set_id, db, user)
    for track in [content.tracks[j] for i in missing for j in (i, i + 1)]:
        if track.status != "ready":
            raise HTTPException(409, f"{track.title} is not analysed yet")
    check_disk()
    check_waiting(db, user)  # one place is enough for all of them, a set has at most nine
    mix_ids = []
    for i in missing:
        mix = Mix(user_id=user.id, a_id=content.tracks[i].id, b_id=content.tracks[i + 1].id)
        db.add(mix)
        db.flush()  # gives the mix its id
        mix_ids.append(mix.id)
        content.rows[i + 1].mix_id, content.rows[i + 1].choice = mix.id, None
    drop_full_mix(db, set_id)  # commits, or the worker could look for mixes that aren't there yet
    for n, mix_id in enumerate(mix_ids):
        try:
            enqueue_mix(mix_id)
        except RedisError:
            # Don't keep mixes that will never be made. The ones before this one are queued.
            # The lock is for put_tracks, which could be putting one of them into another set.
            db.refresh(user, with_for_update=True)
            db.execute(delete(Mix).where(Mix.id.in_(mix_ids[n:])))
            db.commit()
            raise
    return get_set(set_id, db, user)


@router.put("/{set_id}/choices/{position}")
def put_choice(set_id: Id, position: Id, body: ChoiceIn, db: Db, user: CurrentUser) -> SetOut:
    """Pick a plan for one transition. 1 is the transition from the first to the second song."""
    find_changeable_set(db, user, set_id)
    content = read_set(db, set_id)
    i = position - 1
    if i >= len(content.mixes):
        raise HTTPException(404, "Transition not found")
    if not content.all_ready:
        raise HTTPException(409, "Make all transitions first")
    pick = None if body.number is None else body.number - 1
    if pick is not None:
        if pick >= len(content.options[i]):
            raise HTTPException(404, "Mix not found")
        if not content.fits(i, pick):
            raise HTTPException(409, "This mix leaves too little room for the one next to it")
    content.picks[i] = pick
    # All of them, because old picks that no longer fit together are gone from content.picks.
    for row, number in zip(content.rows[1:], content.picks, strict=True):
        row.choice = None if number is None else number + 1
    # SQLAlchemy writes the changed rows before it reads, so this sees the new picks.
    if read_set(db, set_id).choices != content.choices:
        drop_full_mix(db, set_id)
    db.commit()
    return get_set(set_id, db, user)


@router.post("/{set_id}/render", status_code=202)
def render_set(set_id: Id, db: Db, user: CurrentUser) -> SetOut:
    """Queue the full mix. Poll GET /sets/{id} for the status."""
    db.refresh(user, with_for_update=True)  # for the count below
    dj_set = find_changeable_set(db, user, set_id)
    content = read_set(db, set_id)
    if len(content.tracks) < 2:
        raise HTTPException(409, "Add at least two songs first")
    if content.choices is None:
        raise HTTPException(409, content.problem or "Make all transitions first")
    # The file can be gone, like on a new computer. Then it is made again.
    if dj_set.status == "ready" and set_path(set_id).is_file():
        return get_set(set_id, db, user)
    waiting = DjSet.user_id == user.id, DjSet.status.in_(("queued", "rendering"))
    if db.scalar(select(func.count(DjSet.id)).where(*waiting)) >= MAX_RENDERING:
        raise HTTPException(429, "Wait until one of your other full mixes is ready")
    check_disk()
    before = dj_set.status, dj_set.error
    dj_set.status, dj_set.error = "queued", None
    db.commit()  # before queueing, or the worker could skip the set
    try:
        enqueue_set(set_id)
    except RedisError:  # a set that waits for nothing could not be changed any more
        # Only if it still waits: it can be deleted, or a worker that just started has found it.
        waits = DjSet.id == set_id, DjSet.status == "queued"
        db.execute(update(DjSet).where(*waits).values(status=before[0], error=before[1]))
        db.commit()
        raise
    return get_set(set_id, db, user)


@router.get("/{set_id}/audio", response_class=FileResponse)
def get_set_audio(set_id: Id, db: Db, user: CurrentUser) -> FileResponse:
    """The full mix as an MP3."""
    dj_set = find_set(db, user, set_id)
    if dj_set.status != "ready":
        raise HTTPException(409, "The full mix is not ready yet")
    return FileResponse(
        existing(set_path(set_id)),
        filename=f"{dj_set.name}.mp3",
        # The next full mix has the same address, so the browser must ask before it plays a copy.
        headers={"Cache-Control": "no-cache"},
    )


def find_set(db: Session, user: User, set_id: int, lock: bool = False) -> DjSet:
    """The user's own set. Someone else's gives 404 like a missing one, also for an admin.

    `lock` keeps other requests from changing the set until the commit.
    """
    query = select(DjSet).where(DjSet.id == set_id, DjSet.user_id == user.id)
    dj_set = db.scalar(query.with_for_update() if lock else query)
    if dj_set is None:
        raise HTTPException(404, "Set not found")
    return dj_set


def find_changeable_set(db: Session, user: User, set_id: int) -> DjSet:
    """The set, locked for a change. The worker reads it while it makes the full mix."""
    dj_set = find_set(db, user, set_id, lock=True)
    if dj_set.status in ("queued", "rendering"):
        raise HTTPException(409, "Wait until the full mix is ready")
    return dj_set


def drop_full_mix(db: Session, set_id: int) -> None:
    """Save a change that the full mix doesn't have, and delete the full mix.

    The file goes before the commit, while the set is locked. Later it could be a newer one.
    """
    empty = {"status": "draft", "error": None, "duration_s": None}
    db.execute(update(DjSet).where(DjSet.id == set_id).values(**empty))
    db.execute(update(SetTrack).where(SetTrack.set_id == set_id).values(start_s=None))
    set_path(set_id).unlink(missing_ok=True)
    db.commit()


def summary(dj_set: DjSet, n_tracks: int) -> dict:
    fields = ("id", "name", "status", "error", "duration_s", "created_at")
    return {field: getattr(dj_set, field) for field in fields} | {"n_tracks": n_tracks}


def transition(content: SetContent, i: int) -> TransitionOut:
    mix, plans = content.mixes[i], []
    if content.options[i]:
        plans = mix.plans
    return TransitionOut(
        mix_id=mix.id if mix else None,
        status=mix.status if mix else "missing",
        error=mix.error if mix else None,
        problems=(mix.problems or []) if mix else [],
        choice=content.choices[i] + 1 if content.choices else None,
        picked=content.picks[i] is not None,
        options=[
            OptionOut(number=n + 1, fits=content.fits(i, n), **plan) for n, plan in enumerate(plans)
        ],
    )
