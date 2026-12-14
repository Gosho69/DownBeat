"""Analyse Jamendo tracks (beats, grid, key, loudness) into data/analysis/jamendo/<id>.json.

Picks tracks from the train split, the same number from each genre group, with a fixed
random seed so the same tracks come back every run. Tracks that already have a JSON file
are skipped, so the run can be stopped and started again.

Usage (from backend/):
    uv run python ../ml/scripts/analyse_tracks.py --count 10     # 2 per genre group
    uv run python ../ml/scripts/analyse_tracks.py --all          # every downloaded track
"""

import argparse
import random
from collections import defaultdict

from _common import DATA, MANIFESTS, ROOT, read_csv

from downbeat.analysis import ANALYSIS_VERSION, AudioError, analyse, load, save

OUT = DATA / "analysis" / "jamendo"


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
    rng = random.Random(0)
    per_group = max(1, count // len(by_group))
    return [t for group in sorted(by_group) for t in rng.sample(by_group[group], per_group)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--count", type=int, default=10, help="tracks in total, split evenly by genre")
    ap.add_argument("--all", action="store_true", help="every downloaded track, all splits")
    ap.add_argument("--split", default="train")
    ap.add_argument("--device", help="cpu or mps (default: mps when available)")
    args = ap.parse_args()

    tracks = pick_tracks(None if args.all else args.count, args.split)
    print(f"{len(tracks)} tracks")
    for i, t in enumerate(tracks, 1):
        out = OUT / f"{t['jamendo_id']}.json"
        if out.exists() and load(out).analysis_version == ANALYSIS_VERSION:
            continue
        try:
            result = analyse(ROOT / t["file"], genre_group=t["genre_group"], device=args.device)
        except AudioError as e:
            print(f"[{i}/{len(tracks)}] skipped: {e}")
            continue
        save(result, out)
        print(f"[{i}/{len(tracks)}] {t['genre_group']:7} {result.summary()}")


if __name__ == "__main__":
    main()
