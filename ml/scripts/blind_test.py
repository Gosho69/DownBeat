"""Does MixScorer choose better places for a mix than the rules? A blind listening test.

Step 1, with your own songs, analysed before with `downbeat analyse`:  make blind-test
  Takes random pairs that fit and lets the rules and MixScorer each choose where the best mix of
  the rules starts. Where they disagree, both mixes go to data/checks/blind/ as <number>-1.mp3
  and <number>-2.mp3 in random order. Fill in "better" in sheet.csv there, for every pair:
    1 or 2   the mix that you would rather play
    0        they are as good
  Don't look in the folder hidden/ before that, it says which mix is whose.

Step 2, after filling the whole sheet:  make blind-report

The test is one round, decided in advance, so nobody stops at a lucky moment. The app moves all
five mixes and keeps them different, here only the best one moves. A song can be in some pairs,
so the pairs are not fully independent and p is a little too good.

The songs were never used for training. Their names stay in data/, which isn't in git. Only the
counts are saved, in ml/reports/mixscorer-v1/blind_test.json.
"""

import argparse
import json
import random
from collections import Counter
from itertools import permutations
from pathlib import Path

from _common import DATA, REPORTS, ROOT, read_csv, write_csv
from scipy.stats import binomtest

from downbeat.analysis import ANALYSIS_VERSION, Analysis, load
from downbeat.analysis.audio import decode
from downbeat.mixing import MixError, build_variants
from downbeat.mixing.fit import match_problems
from downbeat.mixing.tempo import match_tempo
from downbeat.render.files import write_mp3
from downbeat.render.transition import render_transition
from downbeat.scorer.pick import NAME, compare_places, model_path

SONGS = DATA / "analysis"  # the songs of the library and of the DJs are in folders below it
CLIPS = DATA / "checks" / "blind"
RESULT = REPORTS / "mixscorer-v1" / "blind_test.json"
MAX_PER_SONG = 2  # times one song is used as A, and as B


def sheet() -> Path:
    return CLIPS / "sheet.csv"


def read_sheet() -> list[dict]:
    try:
        return read_csv(sheet())
    except UnicodeError:
        raise SystemExit("sheet.csv: save it as CSV with the encoding UTF-8") from None


def hidden(name: str) -> Path:
    return CLIPS / "hidden" / name


def own_songs(folder: Path) -> list[Analysis]:
    songs, skipped = [], 0
    for path in sorted(folder.glob("*.json")):
        if json.loads(path.read_text()).get("analysis_version") == ANALYSIS_VERSION:
            song = load(path)
            if Path(song.file).exists():
                songs.append(song)
                continue
        skipped += 1
    print(f"{len(songs)} songs. Skipped {skipped}: old analysis, or the song has moved.")
    return songs


def compare(a: Analysis, b: Analysis):
    """The best plan of the rules and the one of MixScorer, or None if there is no other place."""
    rules = build_variants(a, b)[0]
    [model] = compare_places(a, b, [rules])
    return (rules, model) if model.scored_by == NAME else None


def make_clips(songs: list[Analysis], count: int) -> None:
    if not model_path().exists():
        raise SystemExit(f"There is no model in {model_path()}.")
    # Its answers can be in another file or in the notes, so a test is never replaced.
    if sheet().exists() or hidden("key.csv").exists():
        folder = CLIPS.relative_to(ROOT)
        raise SystemExit(f"There is a test in {folder}. For a new one, rename that folder first.")
    hidden("").mkdir(parents=True, exist_ok=True)
    for old in CLIPS.glob("*.mp3"):  # from a run that was stopped
        old.unlink()
    pairs = [
        (a, b)
        for a, b in permutations(songs, 2)
        if match_tempo(a, b).matched and not match_problems(a, b)
    ]
    rng = random.Random(0)
    rng.shuffle(pairs)
    print(f"{len(pairs)} pairs that fit")
    found, as_a, as_b, used = [], Counter(), Counter(), set()
    counts = {"same": 0, "different": 0, "no_other_place": 0}
    for a, b in pairs:
        if len(found) == count:
            break
        if as_a[a.file] == MAX_PER_SONG or as_b[b.file] == MAX_PER_SONG or (b.file, a.file) in used:
            continue
        try:
            plans = compare(a, b)
        except MixError:
            continue
        if plans is None:
            counts["no_other_place"] += 1
            continue
        rules, model = plans
        if (rules.exit_bar, rules.entry_bar) == (model.exit_bar, model.entry_bar):
            counts["same"] += 1
            continue
        counts["different"] += 1
        as_a[a.file] += 1
        as_b[b.file] += 1
        used.add((a.file, b.file))
        found.append((a, b, {"rules": rules, "model": model}))
        print(f"  found {len(found)}", flush=True)
    print(f"MixScorer and the rules: {describe(counts)}")
    if not found:
        raise SystemExit("No pair of mixes to compare.")
    # Each side comes first equally often, because people can prefer the first or the second sound.
    orders = [("rules", "model") if i % 2 else ("model", "rules") for i in range(len(found))]
    rng.shuffle(orders)
    rows, key = [], []
    for (a, b, plans), order in zip(found, orders, strict=True):
        number = f"p{len(rows) + 1:02}"  # with a letter, or spreadsheets turn 01 into 1
        audio_a, audio_b = decode(a.file), decode(b.file)
        for i, side in enumerate(order, 1):
            mix = render_transition(audio_a, audio_b, a, b, plans[side])
            write_mp3(mix, audio_a.sr, CLIPS / f"{number}-{i}.mp3")
        rows.append({"number": number, "better": "", "notes": ""})
        names = {"a": Path(a.file).name, "b": Path(b.file).name}
        key.append({"number": number, "1": order[0], "2": order[1]} | names)
    write_csv(hidden("key.csv"), key)
    hidden("counts.json").write_text(json.dumps(counts))
    write_csv(sheet(), rows)
    if len(rows) < count:
        print(f"Only {len(rows)} of {count} pairs of mixes. More songs give a clearer answer.")
    print(f"Fill in {sheet().relative_to(ROOT)}.")


def describe(counts: dict) -> str:
    return (f"the same place in {counts['same']} pairs of songs, another in {counts['different']}, "
            f"no other place to choose in {counts['no_other_place']}")  # fmt: skip


def count_answers(rows: list[dict], key: list[dict]) -> dict:
    owner = {r["number"]: r for r in key}
    if [r.get("number") for r in rows] != list(owner) or "better" not in rows[0]:
        raise SystemExit("sheet.csv: keep all rows and columns as they were")
    counts = Counter()
    for r in rows:
        answer = (r["better"] or "").strip()
        if answer not in ("0", "1", "2"):
            raise SystemExit(f"sheet.csv, {r['number']}: better must be 1, 2 or 0")
        counts["equal" if answer == "0" else owner[r["number"]][answer]] += 1
    return {name: counts[name] for name in ("model", "rules", "equal")}


def report() -> None:
    if not sheet().exists():
        raise SystemExit("No sheet yet. Run make blind-test first.")
    result = count_answers(read_sheet(), read_csv(hidden("key.csv")))
    counts = json.loads(hidden("counts.json").read_text())
    decided = result["model"] + result["rules"]
    # Sign test: the chance of a result at least this one-sided if both were as good.
    p = round(float(binomtest(result["model"], decided).pvalue), 3) if decided else 1.0
    print(f"MixScorer better {result['model']}, rules better {result['rules']}, "
          f"equal {result['equal']}")  # fmt: skip
    winner = "MixScorer" if result["model"] > result["rules"] else "the rules"
    verdict = f"{winner} chose better" if p < 0.05 else "this can be chance"
    print(f"p = {p}: {verdict}. Before that: {describe(counts)}.")
    saved = result | {"p": p, "places": counts}
    if RESULT.exists() and json.loads(RESULT.read_text()) != saved:
        raise SystemExit(f"Not saved: {RESULT.relative_to(ROOT)} has the result of another test.")
    RESULT.write_text(json.dumps(saved, indent=1) + "\n")
    print(f"Saved {RESULT.relative_to(ROOT)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--clips", action="store_true", help="write the mixes and the sheet")
    ap.add_argument("--pairs", type=int, default=20, help="pairs of mixes to compare")
    ap.add_argument("--songs", type=Path, default=SONGS, help="folder with the analyses")
    args = ap.parse_args()
    if args.clips:
        make_clips(own_songs(args.songs), args.pairs)
    else:
        report()


if __name__ == "__main__":
    main()
