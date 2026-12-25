"""Check by ear that the broken training clips are really broken.

Step 1 (after `make clips`):
    uv run python ../ml/scripts/clips_check.py --clips
  Takes a few random transitions for every kind of mistake from the train split. Puts the good
  and the broken version of each in data/checks/clips/ as <number>-1.mp3 and <number>-2.mp3, in
  random order, and writes the sheet ml/data/manifests/clips_check.csv. Fill in "broken":
    1 or 2   the clip that sounds broken
    ?        you can't tell
  The kind of mistake is in the sheet, so you know what to listen for (see mistakes.py).

Step 2 (after filling the sheet):
    uv run python ../ml/scripts/clips_check.py
"""

import argparse
import random
import shutil
from collections import Counter

from _common import DATA, MANIFESTS, ROOT, keep_old_sheet, read_csv, write_csv
from mistakes import CORRECT, MISTAKES
from training_clips import SHEET as MANIFEST
from training_clips import clip_path

CLIPS = DATA / "checks" / "clips"
SHEET = MANIFESTS / "clips_check.csv"
FIELDS = ["number", "kind", "genres", "clip_1", "clip_2", "broken", "notes"]
TARGET = 0.8  # share of each kind that must be heard. Guessing gives 0.5


def pick(rows: list[dict], per_kind: int) -> list[dict]:
    """The sheet, with the good and the broken clip of each pair in random order."""
    correct = {r["group"]: r for r in rows if r["kind"] == CORRECT}
    picked = []
    for kind in MISTAKES:
        broken = [r for r in rows if r["kind"] == kind and r["split"] == "train"]
        # A random order that stays when transitions are added, so most answers are kept.
        broken.sort(key=lambda r: random.Random(r["clip"]).random())
        for r in broken[:per_kind]:
            clips = [r["clip"], correct[r["group"]]["clip"]]
            # Its own seed: with the one above, the clips picked for their low number would all
            # be shuffled the same way, and the answer would always be 2.
            random.Random(f"order {r['clip']}").shuffle(clips)
            picked.append(
                {
                    "kind": kind,
                    "genres": f"{r['genre_a']} into {r['genre_b']}",
                    "clip_1": clips[0],
                    "clip_2": clips[1],
                }
            )
    return [{"number": f"{n:02}"} | r for n, r in enumerate(picked, 1)]


def make_clips(per_kind: int) -> None:
    if not MANIFEST.exists():
        raise SystemExit("No training clips yet. Run `make clips` first.")
    rows = pick(read_csv(MANIFEST), per_kind)
    old = {(r["clip_1"], r["clip_2"]): r for r in read_csv(SHEET)} if SHEET.exists() else {}
    shutil.rmtree(CLIPS, ignore_errors=True)
    CLIPS.mkdir(parents=True)
    for r in rows:
        before = old.get((r["clip_1"], r["clip_2"]), {})
        r |= {name: before.get(name, "") for name in ("broken", "notes")}
        for i in "12":
            shutil.copy(clip_path(r[f"clip_{i}"]), CLIPS / f"{r['number']}-{i}.mp3")
    keep_old_sheet(SHEET, rows, ["clip_1", "clip_2"], ["broken", "notes"])
    write_csv(SHEET, rows, FIELDS)
    print(f"{len(rows)} pairs in {CLIPS.relative_to(ROOT)}. Fill in {SHEET.relative_to(ROOT)}.")


def report() -> None:
    if not SHEET.exists():
        raise SystemExit("No sheet yet. Run `make clips-check` first.")
    kind_of = {r["clip"]: r["kind"] for r in read_csv(MANIFEST)}
    heard, total = Counter(), Counter()
    for r in read_csv(SHEET):
        answer = r["broken"].strip()
        if answer not in ("", "1", "2", "?"):
            raise SystemExit(f"{SHEET.name}, {r['number']}: broken must be 1, 2 or ?")
        if answer and r["clip_1"] in kind_of and r["clip_2"] in kind_of:  # not made again since
            total[r["kind"]] += 1
            heard[r["kind"]] += answer != "?" and kind_of[r[f"clip_{answer}"]] != CORRECT
    if not total:
        raise SystemExit(f"No answers in {SHEET.name} yet.")
    for kind, n in total.items():
        word = "ok  " if heard[kind] / n >= TARGET else "FAIL"
        print(f"{word} {kind:9} {heard[kind]}/{n} heard")
    print("Make a kind that fails stronger in mistakes.py, or leave it out of training.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--clips", action="store_true", help="write the clips and the sheet")
    ap.add_argument("--per-kind", type=int, default=10, help="pairs for each kind of mistake")
    args = ap.parse_args()
    if args.clips:
        make_clips(args.per_kind)
    else:
        report()


if __name__ == "__main__":
    main()
