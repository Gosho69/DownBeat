"""Assign Jamendo tracks to train / val / test (70/15/15), grouped by artist.

All tracks of one artist land in the same split, so the model is never tested on an artist
it heard in training. The split is balanced inside each genre group and is reproducible
(fixed seed). Output: ml/data/manifests/jamendo_splits.csv.

Usage (from backend/):
    uv run python ../ml/scripts/make_splits.py
"""

import argparse
import random
from collections import Counter, defaultdict

from _common import MANIFESTS, read_csv, write_csv

SPLITS = {"train": 0.70, "val": 0.15, "test": 0.15}


def assign(tracks: list[dict], seed: int) -> dict[str, str]:
    """Return artist_id -> split."""
    # Each artist belongs to the genre group where it has the most tracks.
    by_artist: dict[str, list[dict]] = defaultdict(list)
    for t in tracks:
        by_artist[t["artist_id"]].append(t)
    artist_group = {
        a: Counter(t["genre_group"] for t in ts).most_common(1)[0][0] for a, ts in by_artist.items()
    }

    rng = random.Random(seed)
    result: dict[str, str] = {}
    for group in sorted(set(artist_group.values())):
        artists = sorted(a for a, g in artist_group.items() if g == group)
        rng.shuffle(artists)
        total = sum(len(by_artist[a]) for a in artists)
        filled = dict.fromkeys(SPLITS, 0)
        for a in artists:
            # Greedy: give the artist to the split that is furthest below its target share.
            split = max(SPLITS, key=lambda s: SPLITS[s] * total - filled[s])
            result[a] = split
            filled[split] += len(by_artist[a])
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=13)
    args = ap.parse_args()

    tracks = read_csv(MANIFESTS / "jamendo_tracks.csv")
    artist_split = assign(tracks, args.seed)
    rows = [
        {
            "jamendo_id": t["jamendo_id"],
            "artist_id": t["artist_id"],
            "genre_group": t["genre_group"],
            "split": artist_split[t["artist_id"]],
        }
        for t in tracks
    ]
    write_csv(MANIFESTS / "jamendo_splits.csv", rows)

    table = Counter((r["genre_group"], r["split"]) for r in rows)
    print(f"{'group':8s}" + "".join(f"{s:>7s}" for s in SPLITS))
    for g in sorted({r["genre_group"] for r in rows}):
        print(f"{g:8s}" + "".join(f"{table[(g, s)]:7d}" for s in SPLITS))
    print("Saved ml/data/manifests/jamendo_splits.csv")


if __name__ == "__main__":
    main()
