"""Background jobs. RQ calls these functions with the id of the track, mix or set."""

import logging
import time
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

from sqlalchemy import null, or_, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from downbeat.analysis import Analysis, AudioError, analyse, load, save
from downbeat.analysis.audio import read_tags
from downbeat.analysis.preview import make_preview
from downbeat.core.files import analysis_path, data_path, mix_folder, preview_path, set_path
from downbeat.db.models import DjSet, Mix, SetTrack, Track
from downbeat.db.session import SessionLocal
from downbeat.db.sets import read_set
from downbeat.mixing import MixError, MixPlan, build_variants
from downbeat.mixing.fit import match_problems
from downbeat.mixing.plan import Ramp, Reason
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.render.files import write_variants
from downbeat.render.full_mix import write_full_mix
from downbeat.scorer.pick import pick_by_sound
from downbeat.worker.queue import clear_queue, enqueue_analysis, enqueue_mix, enqueue_set

log = logging.getLogger(__name__)

STORE_WAIT_S = 5


def analyse_track(track_id: int) -> None:
    """Analyse one track and store the result. Clients see the progress in track.status."""
    with SessionLocal() as db:
        track = db.get(Track, track_id)
        if track is None or track.status == "ready":  # deleted, or this job was queued twice
            return
        path, title, genre = data_path(track.audio_path), track.title, track.genre
        needs_artist = track.source == "upload" and track.artist is None
        track.status = "analysing"
        db.commit()
    # No database connection is held from here on, because the analysis takes a while.
    try:
        from_tags = tag_columns(path, needs_artist)
        result = analyse(path, genre_group=genre)
        make_preview(result, preview_path(track_id))
        # Last, so the old analysis stays if something fails: the old mixes belong to it.
        save(result, analysis_path(track_id))
    except AudioError as e:
        update_track(track_id, status="failed", error=with_titles(e, {path: title}))
    except Exception:
        update_track(track_id, status="failed", error="The analysis failed.")
        raise  # so that RQ logs the error
    else:
        ready = {"status": "ready", "error": None} | from_tags | columns(result)

        def write(db: Session) -> None:
            db.execute(update(Track).where(Track.id == track_id).values(**ready))
            fail_old_mixes(db, [track_id])

        store(write)


def fail_old_mixes(db: Session, track_ids: list[int]) -> None:
    """After a new analysis, the bar numbers in the plans of older mixes mean other moments."""
    uses_one = or_(Mix.a_id.in_(track_ids), Mix.b_id.in_(track_ids))
    db.execute(
        update(Mix)
        .where(uses_one, Mix.status == "ready")
        .values(status="failed", error="A song was analysed again", problems=null(), plans=null())
    )


def mix_tracks(mix_id: int) -> None:
    """Plan and render five mixes. Clients see the progress in mix.status."""
    with SessionLocal() as db:
        mix = db.get(Mix, mix_id)
        if mix is None or mix.status == "ready":
            return
        tracks = [(t.id, data_path(t.audio_path), t.title) for t in (mix.a, mix.b)]
        mix.status = "mixing"
        db.commit()
    try:
        a, b = (load(analysis_path(track_id)) for track_id, _, _ in tracks)
        # The analysis of a library track was made elsewhere, so say where the audio is now.
        a.file, b.file = (str(path) for _, path, _ in tracks)
        plans = pick_by_sound(a, b, build_variants(a, b))
        write_variants(a, b, plans, mix_folder(mix_id))
        problems = match_problems(a, b)
    except (AudioError, MixError) as e:
        titles = {path: title for _, path, title in tracks}
        update_mix(mix_id, status="failed", error=with_titles(e, titles))
    except Exception:
        update_mix(mix_id, status="failed", error="The mix failed.")
        raise
    else:
        stored = [plan_json(plan) for plan in plans]
        update_mix(mix_id, status="ready", error=None, problems=problems, plans=stored)


def render_set(set_id: int) -> None:
    """Render the full mix of a set. Clients see the progress in the status of the set."""
    with SessionLocal() as db:
        dj_set = db.get(DjSet, set_id, with_for_update=True)  # it can be deleted at any time
        if dj_set is None or dj_set.status != "queued":
            return
        content = read_set(db, set_id)
        if content.choices is None:  # a song was deleted or analysed again meanwhile
            dj_set.status, dj_set.error = "failed", "Not all transitions are ready."
            db.commit()
            return
        tracks = [(t.id, data_path(t.audio_path), t.title) for t in content.tracks]
        chosen = [mix.plans[n] for mix, n in zip(content.mixes, content.choices, strict=True)]
        dj_set.status = "rendering"
        db.commit()
    try:
        analyses = [load(analysis_path(track_id)) for track_id, _, _ in tracks]
        for analysis, (_, path, _) in zip(analyses, tracks, strict=True):
            analysis.file = str(path)
        pairs = pairwise(analyses)
        plans = [plan_from_json(p, a.file, b.file) for p, (a, b) in zip(chosen, pairs, strict=True)]
        starts, duration = write_full_mix(analyses, plans, set_path(set_id))
    except (AudioError, MixError) as e:
        titles = {path: title for _, path, title in tracks}
        update_set(set_id, status="failed", error=with_titles(e, titles))
    except Exception:
        update_set(set_id, status="failed", error="The full mix failed.")
        raise
    else:
        start_of = {track_id: s for (track_id, _, _), s in zip(tracks, starts, strict=True)}
        update_set(set_id, start_of, status="ready", error=None, duration_s=duration)


def plan_json(plan: MixPlan) -> dict:
    """The plan as the app gets it: with the name of the technique, without our file paths."""
    fields = plan.to_dict()
    del fields["a"], fields["b"]
    return {"name": TECHNIQUES[plan.technique].name} | fields


def plan_from_json(stored: dict, a: str, b: str) -> MixPlan:
    """The opposite of plan_json: a plan from the database, for the renderer."""
    fields = {key: value for key, value in stored.items() if key != "name"}
    fields["ramps"] = [Ramp(**r) for r in stored["ramps"]]
    fields["reasons"] = [Reason(**r) for r in stored["reasons"]]
    return MixPlan(a=a, b=b, **fields)


def with_titles(error: Exception, titles: dict[Path, str]) -> str:
    """The message names our files on disk. The user knows the tracks by their titles."""
    message = str(error)
    # Whole paths and long names first: 234.mp3 is also a part of audio/1234.mp3.
    titles = dict(sorted(titles.items(), key=lambda item: -len(item[0].name)))
    for name_of in (lambda p: str(p.resolve()), str, lambda p: p.name):
        for path, title in titles.items():
            message = message.replace(name_of(path), title)
    return message


def tag_columns(path: Path, needs_artist: bool) -> dict:
    """What the tags of the file add to the track. The playlist import compares these columns."""
    tags = read_tags(path)
    found = {"isrc": tags.isrc}
    # This also replaces a title that was given without an artist. The web app never sends one.
    if needs_artist and tags.artist:
        found["artist"] = tags.artist
        # Only together: a file name like "Artist - Title" says more than a title alone.
        if tags.title:
            found["title"] = tags.title
    return found


def columns(result: Analysis) -> dict:
    return {
        "duration_s": result.duration_s,
        "bpm": result.bpm,
        "key_camelot": result.camelot,
        "key_conf": result.key_confidence,
        "lufs": result.lufs,
    }


def store(write: Callable[[Session], object]) -> None:
    """Try until the database answers, so that a break in the connection doesn't cost a finished
    mix. The time limit of the job ends this too."""
    while True:
        try:
            with SessionLocal() as db:
                write(db)
                db.commit()
            return
        except OperationalError:
            log.warning("The database can't be reached, trying again in %d seconds", STORE_WAIT_S)
            time.sleep(STORE_WAIT_S)


def update_track(track_id: int, **values) -> None:
    store(lambda db: db.execute(update(Track).where(Track.id == track_id).values(**values)))


def update_mix(mix_id: int, **values) -> None:
    store(lambda db: db.execute(update(Mix).where(Mix.id == mix_id).values(**values)))


def update_set(set_id: int, start_of: dict[int, float] | None = None, **values) -> None:
    """`start_of` has the second at which each track starts, by the id of the track."""

    def write(db: Session) -> None:
        if not db.execute(update(DjSet).where(DjSet.id == set_id).values(**values)).rowcount:
            set_path(set_id).unlink(missing_ok=True)  # the set was deleted in the meantime
            return
        for track_id, start_s in (start_of or {}).items():
            row = SetTrack.set_id == set_id, SetTrack.track_id == track_id
            db.execute(update(SetTrack).where(*row).values(start_s=start_s))

    store(write)


def fail_interrupted() -> None:
    """Mark tracks, mixes and sets that a stopped worker left half done.

    Runs when the worker starts and after a job that went wrong. There is only one worker, so no
    other job is running then.
    """
    with SessionLocal() as db:
        db.execute(
            update(Track)
            .where(Track.status == "analysing")
            .values(status="failed", error="The analysis was interrupted.")
        )
        db.execute(
            update(Mix)
            .where(Mix.status == "mixing")
            .values(status="failed", error="The mix was interrupted.")
        )
        db.execute(
            update(DjSet)
            .where(DjSet.status == "rendering")
            .values(status="failed", error="The full mix was interrupted.")
        )
        db.commit()
    for unfinished in data_path("sets").glob("*.tmp.mp3"):
        unfinished.unlink()


def queue_waiting() -> None:
    """Queue all waiting tracks, mixes and sets again, because Redis may have lost their jobs.

    Runs after fail_interrupted(). The queue is emptied before we read the database, so nothing
    is done twice, and a job that the API adds in between is not lost.
    """
    clear_queue()
    with SessionLocal() as db:
        tables = (Track, enqueue_analysis), (Mix, enqueue_mix), (DjSet, enqueue_set)
        for table, enqueue in tables:
            waiting = select(table.id).where(table.status == "queued").order_by(table.id)
            for row_id in db.scalars(waiting):
                enqueue(row_id)
