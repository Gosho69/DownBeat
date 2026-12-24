"""Background jobs. RQ calls these functions with the id of the track."""

from sqlalchemy import update

from downbeat.analysis import Analysis, AudioError, analyse, save
from downbeat.analysis.preview import make_preview
from downbeat.core.files import analysis_path, data_path, preview_path
from downbeat.db.models import Track
from downbeat.db.session import SessionLocal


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
        # The message names our file on disk. The user knows the track by its title.
        message = str(e).replace(str(path.resolve()), title).replace(path.name, title)
        update_track(track_id, status="failed", error=message)
    except Exception:
        update_track(track_id, status="failed", error="The analysis failed.")
        raise  # so that RQ logs the error
    else:
        update_track(track_id, status="ready", error=None, **columns(result))


def columns(result: Analysis) -> dict:
    return {
        "duration_s": result.duration_s,
        "bpm": result.bpm,
        "key_camelot": result.camelot,
        "key_conf": result.key_confidence,
        "lufs": result.lufs,
    }


def update_track(track_id: int, **values) -> None:
    with SessionLocal() as db:
        db.execute(update(Track).where(Track.id == track_id).values(**values))
        db.commit()


def fail_interrupted() -> None:
    """Mark tracks that a stopped worker left half done.

    Runs when the worker starts. There is only one worker, so nothing else is analysing then.
    """
    with SessionLocal() as db:
        db.execute(
            update(Track)
            .where(Track.status == "analysing")
            .values(status="failed", error="The analysis was interrupted.")
        )
        db.commit()
