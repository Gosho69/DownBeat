"""Describe how every library track sounds, so Discover can suggest songs like the ones you keep.

MuQ listens to the 30 second preview of each track. The average of its output is 1024 numbers.
All songs have a large part of these numbers in common, so the average song is subtracted. What
stays is what makes a song different from the others. Because of that average, every run does all
tracks again.

Usage (from backend/), after load_library.py:
    uv run python ../ml/scripts/embed_library.py
"""

import argparse

import numpy as np
from clip_features import check_device, read_clip
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from downbeat.analysis.audio import AudioError
from downbeat.analysis.beats import default_device
from downbeat.analysis.preview import PREVIEW_S
from downbeat.core.files import preview_path
from downbeat.db.models import Track, TrackEmbedding
from downbeat.db.session import SessionLocal
from downbeat.features.muq import LAYERS, embed

LAYER = LAYERS.index(9)  # the same as MixScorer


def compared_to_average(vectors: np.ndarray) -> np.ndarray:
    """One row per song: its difference from the average song, with length 1."""
    different = vectors - vectors.mean(axis=0)
    return different / np.linalg.norm(different, axis=1, keepdims=True)


def store(db: Session, found: dict[int, np.ndarray]) -> None:
    """Replaces all embeddings at once. Discover sees the old ones until the commit."""
    vectors = compared_to_average(np.stack(list(found.values())))
    rows = [{"track_id": i, "embedding": v} for i, v in zip(found, vectors, strict=True)]
    db.execute(delete(TrackEmbedding))
    db.execute(insert(TrackEmbedding), rows)
    db.commit()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--device", default=default_device())
    device = ap.parse_args().device

    library = select(Track.id).where(Track.owner_id.is_(None), Track.status == "ready")
    with SessionLocal() as db:
        ids = db.scalars(library.order_by(Track.id)).all()
    # No database connection is held from here on, because MuQ takes minutes.
    previews = {i: preview_path(i) for i in ids if preview_path(i).exists()}
    print(f"{len(ids)} library tracks, {len(previews)} with a preview, on {device}")
    if len(previews) < 2:
        raise SystemExit("Nothing to compare. Run `make load-library` first.")

    found = {}
    for number, (track_id, preview) in enumerate(previews.items(), start=1):
        try:
            clip = read_clip(preview, PREVIEW_S)
        except AudioError as e:  # a song under 30 s has a shorter preview
            print(f"  left out: {e}")
            continue
        if not found and device != "cpu":
            check_device(clip, device)
        found[track_id] = embed(clip[None], device)[0, LAYER].mean(axis=0)
        if number % 25 == 0:
            print(f"  {number} of {len(previews)}", flush=True)
    if len(found) < 2:
        raise SystemExit("Too few previews could be read. Nothing was changed.")
    with SessionLocal() as db:
        store(db, found)
    print(f"{len(found)} songs embedded. Discover uses them from now on.")


if __name__ == "__main__":
    main()
