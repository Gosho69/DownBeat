"""Check the rule-based mixer by ear.

Step 1 (after `make analyse N=20`):
    uv run python ../ml/scripts/mix_check.py --clips
  First checks that every pair of analysed tracks gets five plans. Then takes random good
  matches that weren't in an earlier round, renders the best mix of each into
  data/checks/mixes/, and writes the sheet ml/data/manifests/mix_check.csv. One clip per
  pair, because ratings differ between pairs far more than between mixes of one pair.
  Fill in "rating" for every clip:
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

from _common import DATA, MANIFESTS, ROOT, keep_old_sheet, read_csv, write_csv
from analyse_check import ANALYSED

from downbeat.analysis import Analysis, load
from downbeat.mixing import MixError, build_variants
from downbeat.mixing.fit import GOOD_FIT, match_problems, song_fit
from downbeat.mixing.tempo import match_tempo
from downbeat.mixing.variants import VARIANTS
from downbeat.render.files import write_variants

CLIPS = DATA / "checks" / "mixes"
SHEET = MANIFESTS / "mix_check.csv"
SHOWN = ["a", "b", "genres", "variant", "technique", "exit_bar", "entry_bar", "fit", "score"]
FIELDS = [*SHOWN, "rating", "notes"]
PLAYABLE = 3
TARGET = 0.85  # share of clips that must be playable
MAX_PER_SONG = 2  # times one song is used as A, and as B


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


def heard_pairs() -> set[frozenset[str]]:
    """Pairs from earlier rounds, whose sheets are kept as mix_check_round1.csv and so on."""
    sheets = MANIFESTS.glob("mix_check_round*.csv")
    return {frozenset((r["a"], r["b"])) for sheet in sheets for r in read_csv(sheet)}


def pick_pairs(
    pairs: list[tuple[str, str]], tracks: dict[str, Analysis], count: int
) -> list[tuple[str, str]]:
    """Random good matches, the same every run, with each song used only a few times."""
    good = [(x, y) for x, y in pairs if not match_problems(tracks[x], tracks[y])]
    print(f"{len(good)} of them are good matches")
    random.Random(0).shuffle(good)
    picked, as_a, as_b = [], Counter(), Counter()
    for x, y in good:
        if as_a[x] < MAX_PER_SONG and as_b[y] < MAX_PER_SONG and (y, x) not in picked:
            picked.append((x, y))
            as_a[x] += 1
            as_b[y] += 1
    return picked[:count]


def keep_ratings(rows: list[dict], old: list[dict]) -> None:
    """Copy earlier ratings to rows that still show the same mix."""
    before = {tuple(r.get(f) for f in SHOWN): r for r in old}
    for row in rows:
        same = before.get(tuple(row[f] for f in SHOWN))
        if same:
            row |= {f: same[f] for f in ("rating", "notes")}


def make_clips(count: int) -> None:
    tracks = analysed_tracks()
    rows = []
    heard = heard_pairs()
    new = [p for p in check_all_pairs(tracks) if frozenset(p) not in heard]
    for n, (x, y) in enumerate(pick_pairs(new, tracks, count), 1):
        a, b = tracks[x], tracks[y]
        plans = build_variants(a, b)[:1]
        folder = CLIPS / f"{n:02}-{x}-{y}"
        write_variants(a, b, plans, folder)
        print(f"  {folder.relative_to(ROOT)}")
        for i, plan in enumerate(plans, 1):
            values = [x, y, f"{a.genre_group} into {b.genre_group}", i, plan.technique,
                      plan.exit_bar, plan.entry_bar, f"{song_fit(a, b).score:.2f}",
                      f"{plan.score:.3f}", "", ""]  # fmt: skip
            rows.append(dict(zip(FIELDS, map(str, values), strict=True)))
    if not rows:
        raise SystemExit("No analysed tracks. Run `make analyse N=20` first.")
    if SHEET.exists():
        keep_ratings(rows, read_csv(SHEET))
    keep_old_sheet(SHEET, rows, SHOWN, ["rating", "notes"])
    write_csv(SHEET, rows, FIELDS)
    print(f"{len(rows)} clips. Fill in {SHEET.relative_to(ROOT)}, then run without --clips.")


def print_groups(rows: list[dict]) -> None:
    """The same result by whether the beats match and by how well the songs fit."""
    groups = {}
    for row in rows:
        if not row["rating"].strip():
            continue
        a, b = (load(ANALYSED / f"{row[side]}.json") for side in "ab")
        beats = "beats match" if match_tempo(a, b).matched else "beats don't match"
        fit = "songs fit" if song_fit(a, b).score >= GOOD_FIT else "songs don't fit"
        for name in (beats, fit):
            groups.setdefault(name, []).append(float(row["rating"]) >= PLAYABLE)
    for name, good in sorted(groups.items()):
        print(f"  {name:18} {sum(good)}/{len(good)} playable")


def ratings(rows: list[dict]) -> list[tuple[str, float]]:
    """(technique, rating) of every rated clip."""
    rated = []
    for row in rows:
        cell = row["rating"].strip()
        if cell and cell not in ("1", "1.5", "2", "2.5", "3", "3.5", "4", "4.5", "5"):
            place = f"{row['a']} into {row['b']}, variant {row['variant']}"
            raise SystemExit(
                f"{SHEET.name}, {place}: rating must be 1 to 5 in half steps, not {cell!r}"
            )
        if cell:
            rated.append((row["technique"], float(cell)))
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
    ap.add_argument("--pairs", type=int, default=20, help="pairs to mix, one clip each")
    args = ap.parse_args()
    if args.clips:
        make_clips(args.pairs)
    else:
        report(SHEET)
        print_groups(read_csv(SHEET))


if __name__ == "__main__":
    main()
