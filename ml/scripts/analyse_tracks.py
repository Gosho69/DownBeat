"""Analyse Jamendo tracks into data/analysis/jamendo/<id>.json and write their previews.

Picks tracks from the train split, the same number from each genre group, with a fixed
random seed so the same tracks come back every run. Tracks that already have a JSON file
are skipped, so the run can be stopped and started again.

Usage (from backend/):
    uv run python ../ml/scripts/analyse_tracks.py --count 10     # 2 per genre group
    uv run python ../ml/scripts/analyse_tracks.py --all          # every downloaded track
"""

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from _common import DATA, MANIFESTS, ROOT, read_csv

from downbeat.analysis import ANALYSIS_VERSION, AudioError, analyse, load, save
from downbeat.analysis.audio import decode
from downbeat.analysis.preview import write_preview

OUT = DATA / "analysis" / "jamendo"
PREVIEWS = DATA / "previews" / "jamendo"


def pick_tracks(count: int | None, split: str) -> list[dict]:
    splits = {r["jamendo_id"]: r["split"] for r in read_csv(MANIFESTS / "jamendo_splits.csv")}
    tracks = [
        t
        for t in read_csv(MANIFESTS / "jamendo_tracks.csv")
        if (ROOT / t["file"]).exists() and (count is None or splits.get(t["jamendo_id"]) == split)
    ]
    if count is None:
        return tracks
    by_group = defaultdict(list)
    for t in sorted(tracks, key=lambda t: int(t["jamendo_id"])):
        by_group[t["genre_group"]].append(t)
    # Shuffle each group once and take the first ones, so a bigger count keeps the same
    # tracks and adds new ones.
    picked = []
    for group in sorted(by_group):
        random.Random(0).shuffle(by_group[group])
        picked += by_group[group][: max(1, count // len(by_group))]
    return picked


def is_current(path: Path) -> bool:
    """True if the track was already analysed with this version of the code."""
    return path.exists() and json.loads(path.read_text())["analysis_version"] == ANALYSIS_VERSION


def make_preview(analysis, path: Path) -> None:
    audio = decode(analysis.file)
    write_preview(audio.samples, audio.sr, analysis.preview_start_s, analysis.lufs, path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument(
        "--count",
        type=int,
        default=10,
        help="tracks in total, rounded to the same number per genre",
    )
    ap.add_argument("--all", action="store_true", help="every downloaded track, all splits")
    ap.add_argument("--split", default="train", choices=["train", "val", "test"])
    ap.add_argument("--device", help="cpu or mps (default: mps when available)")
    args = ap.parse_args()

    tracks = pick_tracks(None if args.all else args.count, args.split)
    if not tracks:
        raise SystemExit("No audio found. Run `make data-jamendo` first.")
    print(f"{len(tracks)} tracks")
    for i, t in enumerate(tracks, 1):
        out = OUT / f"{t['jamendo_id']}.json"
        preview = PREVIEWS / f"{t['jamendo_id']}.mp3"
        if is_current(out):
            if not preview.exists():  # stopped between the JSON and the preview
                make_preview(load(out), preview)
            continue
        try:
            result = analyse(ROOT / t["file"], genre_group=t["genre_group"], device=args.device)
        except AudioError as e:
            print(f"[{i}/{len(tracks)}] skipped: {e}")
            continue
        save(result, out)
        make_preview(result, preview)
        print(
            f"[{i}/{len(tracks)}] {t['genre_group']:7} {result.summary()}"
            f" ({sum(result.timings_s.values()):.0f} s)"
        )


if __name__ == "__main__":
    main()
