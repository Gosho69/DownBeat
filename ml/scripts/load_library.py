"""Put the analysed Jamendo tracks into the database, as library tracks that every user sees.

A library track has no owner. Its analysis and preview are copied to where the app looks for
them. The script can run again at any time: it adds new tracks and refreshes the old ones.

Usage (from backend/), after `make migrate` and `make analyse-all`:
    uv run python ../ml/scripts/load_library.py
"""

import shutil
from html import unescape

from _common import MANIFESTS, ROOT, read_csv
from analyse_tracks import OUT, PREVIEWS, is_current
from sqlalchemy import select
from sqlalchemy.orm import Session

from downbeat.analysis import load
from downbeat.core.files import analysis_path, preview_path
from downbeat.db.models import Track
from downbeat.db.session import SessionLocal
from downbeat.worker.jobs import columns, fail_old_mixes


def load_library(db: Session) -> tuple[int, int]:
    """Returns how many tracks were added, and how many are left out for now."""
    known = {t.audio_path: t for t in db.scalars(select(Track).where(Track.owner_id.is_(None)))}
    added = missing = 0
    changed, copies = [], []  # tracks with a new analysis, and files to copy
    for row in read_csv(MANIFESTS / "jamendo_tracks.csv"):
        analysis = OUT / f"{row['jamendo_id']}.json"
        preview = PREVIEWS / f"{row['jamendo_id']}.mp3"
        if not ((ROOT / row["file"]).exists() and is_current(analysis) and preview.exists()):
            missing += 1
            continue
        audio_path = row["file"].removeprefix("data/")
        track = known.get(audio_path)
        if track is None:
            track = Track(audio_path=audio_path, source="jamendo")
            db.add(track)
            added += 1
        # Jamendo writes & as &amp; in names.
        track.title = unescape(row["name"])[:200]
        track.artist = unescape(row["artist_name"])[:200]
        track.genre = row["genre_group"]
        track.license = row["licence_url"]
        track.status, track.error = "ready", None
        for name, value in columns(load(analysis)).items():
            setattr(track, name, value)
        db.flush()  # gives a new track its id
        current = analysis_path(track.id)
        if not (current.exists() and current.read_bytes() == analysis.read_bytes()):
            changed.append(track.id)
        copies += [(analysis, current), (preview, preview_path(track.id))]
    fail_old_mixes(db, changed)
    db.commit()
    # Last. If the script stops here, the next run still sees which analyses are new.
    for source, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return added, missing


def main() -> None:
    with SessionLocal() as db:
        added, missing = load_library(db)
    print(f"{added} tracks added to the library.")
    if missing:
        print(f"{missing} left out: not analysed yet. Run `make analyse-all`, then this again.")


if __name__ == "__main__":
    main()
