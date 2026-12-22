"""Check the rule-based mixer by ear.

Step 1 (after `make analyse N=20`):
    uv run python ../ml/scripts/mix_check.py --clips
  First checks that every pair of analysed tracks gets five plans. Then mixes some pairs,
  half of them within one genre and half across genres, into data/checks/mixes/, and writes
  the sheet ml/data/manifests/mix_check.csv. Fill in "rating" for every clip:
    1  broken: beats or keys clash, words cut off, a hole in the sound
    2  bad
    3  playable, nobody on the dance floor would complain
    4  good
    5  I would play this

Step 2 (after filling the sheet):
    uv run python ../ml/scripts/mix_check.py

Only tracks from the train split are used, because the rules are tuned on the result.
"""

import argparse
import random
from collections import Counter
from itertools import permutations
from pathlib import Path

from _common import DATA, MANIFESTS, ROOT, read_csv, write_csv
from analyse_check import ANALYSED

from downbeat.analysis import Analysis, load
from downbeat.mixing import MixError, build_variants
from downbeat.mixing.variants import VARIANTS
from downbeat.render.files import write_variants

CLIPS = DATA / "checks" / "mixes"
SHEET = MANIFESTS / "mix_check.csv"
SHOWN = ["a", "b", "genres", "variant", "technique", "exit_bar", "entry_bar", "score"]
FIELDS = [*SHOWN, "rating", "notes"]
PLAYABLE = 3
TARGET = 0.8  # share of clips that must be playable


def analysed_tracks() -> dict[str, Analysis]:
    splits = {r["jamendo_id"]: r["split"] for r in read_csv(MANIFESTS / "jamendo_splits.csv")}
    paths = [p for p in sorted(ANALYSED.glob("*.json")) if splits.get(p.stem) == "train"]
    tracks = {p.stem: load(p) for p in paths}
    return {track_id: t for track_id, t in tracks.items() if t.bar_levels}


def check_all_pairs(tracks: dict[str, Analysis]) -> list[tuple[str, str]]:
    """Plan every pair without rendering. Returns the pairs that can be mixed."""
    good, tempo_matched = [], 0
    for x, y in permutations(tracks, 2):
        try:
            plans = build_variants(tracks[x], tracks[y])
        except MixError as e:
            print(f"  {x} into {y}: {e}")
            continue
        if len(plans) < VARIANTS:
            print(f"  {x} into {y}: only {len(plans)} plans")
        good.append((x, y))
        tempo_matched += any(p.length_bars for p in plans)
    print(f"{len(good)} pairs can be mixed, {tempo_matched} of them with an overlap")
    return good


def pick_pairs(
    pairs: list[tuple[str, str]], tracks: dict[str, Analysis], count: int
) -> list[tuple[str, str]]:
    """Half the pairs within one genre and half across genres, the same ones every run."""
    random.Random(0).shuffle(pairs)
    same = [p for p in pairs if tracks[p[0]].genre_group == tracks[p[1]].genre_group]
    mixed = [p for p in pairs if p not in same]
    picked = same[: count // 2]
    return picked + mixed[: count - len(picked)]


def keep_ratings(rows: list[dict], old: list[dict]) -> None:
    """Copy earlier ratings to rows that still show the same mix."""
    before = {tuple(r[f] for f in SHOWN): r for r in old}
    for row in rows:
        same = before.get(tuple(row[f] for f in SHOWN))
        if same:
            row |= {f: same[f] for f in ("rating", "notes")}


def make_clips(count: int) -> None:
    tracks = analysed_tracks()
    rows = []
    for x, y in pick_pairs(check_all_pairs(tracks), tracks, count):
        a, b = tracks[x], tracks[y]
        plans = build_variants(a, b)
        folder = CLIPS / f"{x}-{y}"
        write_variants(a, b, plans, folder)
        print(f"  {folder.relative_to(ROOT)}")
        for i, plan in enumerate(plans, 1):
            values = [x, y, f"{a.genre_group} into {b.genre_group}", i, plan.technique,
                      plan.exit_bar, plan.entry_bar, f"{plan.score:.3f}", "", ""]  # fmt: skip
            rows.append(dict(zip(FIELDS, map(str, values), strict=True)))
    if not rows:
        raise SystemExit("No analysed tracks. Run `make analyse N=20` first.")
    if SHEET.exists():
        keep_ratings(rows, read_csv(SHEET))
    write_csv(SHEET, rows, FIELDS)
    print(f"{len(rows)} clips. Fill in {SHEET.relative_to(ROOT)}, then run without --clips.")


def ratings(rows: list[dict]) -> list[tuple[str, int]]:
    """(technique, rating) of every rated clip."""
    rated = []
    for row in rows:
        cell = row["rating"].strip()
        if cell and cell not in ("1", "2", "3", "4", "5"):
            place = f"{row['a']} into {row['b']}, variant {row['variant']}"
            raise SystemExit(f"{SHEET.name}, {place}: rating must be 1 to 5, not {cell!r}")
        if cell:
            rated.append((row["technique"], int(cell)))
    return rated


def report(sheet: Path) -> None:
    if not sheet.exists():
        raise SystemExit("No sheet yet. Run `make mix-check` first.")
    rows = read_csv(sheet)
    rated = ratings(rows)
    if not rated:
        raise SystemExit(f"No ratings in {sheet.name} yet.")
    total = Counter(technique for technique, _ in rated)
    playable = Counter(technique for technique, rating in rated if rating >= PLAYABLE)
    for technique, n in total.most_common():
        print(f"  {technique:13} {playable[technique]}/{n} playable")
    share = playable.total() / len(rated)
    word = "ok  " if share >= TARGET else "FAIL"
    print(f"{word} {share:.0%} playable, target {TARGET:.0%} ({len(rated)}/{len(rows)} rated)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--clips", action="store_true", help="write the clips and the sheet")
    ap.add_argument("--pairs", type=int, default=8, help="pairs to mix, 5 clips each")
    args = ap.parse_args()
    if args.clips:
        make_clips(args.pairs)
    else:
        report(SHEET)


if __name__ == "__main__":
    main()
