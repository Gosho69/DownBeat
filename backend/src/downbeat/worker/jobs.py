"""Background jobs. RQ calls these functions with the id of the track or the mix."""

import logging
import time
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError

from downbeat.analysis import Analysis, AudioError, analyse, load, save
from downbeat.analysis.preview import make_preview
from downbeat.core.files import analysis_path, data_path, mix_folder, preview_path
from downbeat.db.models import Mix, Track
from downbeat.db.session import SessionLocal
from downbeat.mixing import MixError, MixPlan, build_variants
from downbeat.mixing.fit import match_problems
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.render.files import write_variants
from downbeat.scorer.pick import pick_by_sound
from downbeat.worker.queue import clear_queue, enqueue_analysis, enqueue_mix

log = logging.getLogger(__name__)

SAVE_WAIT_S = 5


def analyse_track(track_id: int) -> None:
    """Analyse one track and store the result. Clients see the progress in track.status."""
    with SessionLocal() as db:
        track = db.get(Track, track_id)
        if track is None or track.status == "ready":  # deleted, or this job was queued twice
            return
        path, title, genre = data_path(track.audio_path), track.title, track.genre
        track.status = "analysing"
        db.commit()
    # No database connection is held from here on, because the analysis takes a while.
    try:
        result = analyse(path, genre_group=genre)
        save(result, analysis_path(track_id))
        make_preview(result, preview_path(track_id))
    except AudioError as e:
        update_track(track_id, status="failed", error=with_titles(e, {path: title}))
    except Exception:
        update_track(track_id, status="failed", error="The analysis failed.")
        raise  # so that RQ logs the error
    else:
        update_track(track_id, status="ready", error=None, **columns(result))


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


def plan_json(plan: MixPlan) -> dict:
    """The plan as the app gets it: with the name of the technique, without our file paths."""
    fields = plan.to_dict()
    del fields["a"], fields["b"]
    return {"name": TECHNIQUES[plan.technique].name} | fields


def with_titles(error: Exception, titles: dict[Path, str]) -> str:
    """The message names our files on disk. The user knows the tracks by their titles."""
    message = str(error)
    # Whole paths and long names first: 234.mp3 is also a part of audio/1234.mp3.
    titles = dict(sorted(titles.items(), key=lambda item: -len(item[0].name)))
    for name_of in (lambda p: str(p.resolve()), str, lambda p: p.name):
        for path, title in titles.items():
            message = message.replace(name_of(path), title)
    return message


def columns(result: Analysis) -> dict:
    return {
        "duration_s": result.duration_s,
        "bpm": result.bpm,
        "key_camelot": result.camelot,
        "key_conf": result.key_confidence,
        "lufs": result.lufs,
    }


def update_track(track_id: int, **values) -> None:
    save_row(Track, track_id, values)


def update_mix(mix_id: int, **values) -> None:
    save_row(Mix, mix_id, values)


def save_row(table: type[Track] | type[Mix], row_id: int, values: dict) -> None:
    """Try until the database answers, so that a break in the connection doesn't cost a finished
    mix. The time limit of the job ends this too."""
    while True:
        try:
            with SessionLocal() as db:
                db.execute(update(table).where(table.id == row_id).values(**values))
                db.commit()
            return
        except OperationalError:
            log.warning("The database can't be reached, trying again in %d seconds", SAVE_WAIT_S)
            time.sleep(SAVE_WAIT_S)


def fail_interrupted() -> None:
    """Mark tracks and mixes that a stopped worker left half done.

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
        db.commit()


def queue_waiting() -> None:
    """Queue all waiting tracks and mixes again, because Redis may have lost their jobs.

    Runs after fail_interrupted(). The queue is emptied before we read the database, so nothing
    is done twice, and a job that the API adds in between is not lost.
    """
    clear_queue()
    with SessionLocal() as db:
        for table, enqueue in ((Track, enqueue_analysis), (Mix, enqueue_mix)):
            waiting = select(table.id).where(table.status == "queued").order_by(table.id)
            for row_id in db.scalars(waiting):
                enqueue(row_id)
