"""Check the analysis by ear and against Mixxx.

Step 1 (after analyse_tracks.py):
    uv run python ../ml/scripts/analyse_check.py --clips
  Writes a 30 s clip per analysed track to data/checks/ with a click on every beat and a
  higher, louder click on every bar start. Also writes the sheet
  ml/data/manifests/analysis_check.csv. For each clip fill in:
    beats_ok      y/n  do the clicks sit on the beat all the way through?
    downbeats_ok  y/n  does the high click land on the "one" of each bar?
    mixxx_bpm     the BPM Mixxx shows for the same track
    mixxx_key     the key Mixxx shows ("8A", "Am" or "A minor" all work)

Step 2 (after filling the sheet):
    uv run python ../ml/scripts/analyse_check.py
  Prints our values next to Mixxx's and whether the week 3 targets are met.
"""

import argparse

import numpy as np
import soundfile as sf
from _common import DATA, MANIFESTS, ROOT, keep_old_sheet, read_csv, write_csv

from downbeat.analysis import load
from downbeat.analysis.audio import decode
from downbeat.analysis.key import camelot_distance, to_camelot

ANALYSED = DATA / "analysis" / "jamendo"
CLIPS = DATA / "checks"
SHEET = MANIFESTS / "analysis_check.csv"
CLIP_S = 30.0
GRID = ["bpm", "first_bar_s", "steady_tempo", "downbeat_agreement"]  # what the clicks depend on
EAR = ["beats_ok", "downbeats_ok"]
MIXXX = ["mixxx_bpm", "mixxx_key", "notes"]
FIELDS = ["jamendo_id", "genre_group", "name", *GRID, "camelot", "clip", *EAR, *MIXXX]


def click(sr: int, freq: float, level: float) -> np.ndarray:
    """A 30 ms sine burst that fades out quickly."""
    t = np.arange(int(0.03 * sr)) / sr
    return level * np.sin(2 * np.pi * freq * t) * np.exp(-t * 120)


def write_clip(analysis, out_path) -> None:
    audio = decode(analysis.file)
    sr = audio.sr
    # Start on the bar closest to 40 % into the track, past most intros.
    bars = np.array(analysis.bars)
    start = float(bars[np.argmin(np.abs(bars - 0.4 * audio.duration))])
    a, b = int(start * sr), int((start + CLIP_S) * sr)
    mix = audio.mono[a:b] * 0.6

    bar_times = set(np.round(analysis.bars, 3))
    for t in analysis.beats:
        if not start <= t < start + CLIP_S:
            continue
        is_bar = round(t, 3) in bar_times
        c = click(sr, 2000 if is_bar else 1000, 0.5 if is_bar else 0.25)
        i = int((t - start) * sr)
        n = min(len(c), len(mix) - i)
        mix[i : i + n] += c[:n]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out_path, np.clip(mix, -1, 1), sr)


def make_clips() -> None:
    names = {t["jamendo_id"]: t for t in read_csv(MANIFESTS / "jamendo_tracks.csv")}
    old = {r["jamendo_id"]: r for r in read_csv(SHEET)} if SHEET.exists() else {}
    rows = []
    for path in sorted(ANALYSED.glob("*.json")):
        analysis = load(path)
        track_id = path.stem
        clip = CLIPS / f"{track_id}.wav"
        write_clip(analysis, clip)
        row = {
            "jamendo_id": track_id,
            "genre_group": analysis.genre_group,
            "name": names.get(track_id, {}).get("name", ""),
            "bpm": f"{analysis.bpm:.2f}",
            "first_bar_s": f"{analysis.bars[0]:.2f}",
            "steady_tempo": "y" if analysis.steady_tempo else "n",
            "downbeat_agreement": f"{analysis.downbeat_agreement:.2f}",
            "camelot": analysis.camelot,
            "clip": str(clip.relative_to(ROOT)),
        }
        # Keep what was already filled in. The ear answers only count for the same clicks.
        before = old.pop(track_id, {})
        same_grid = all(before.get(f) == row[f] for f in GRID)
        for f in MIXXX + (EAR if same_grid else []):
            row[f] = before.get(f, "")
        rows.append(row)
        print(f"  {clip.relative_to(ROOT)}")
    rows += old.values()  # rows whose JSON is gone keep their answers
    keep_old_sheet(SHEET, rows, ["jamendo_id", *GRID], EAR)
    write_csv(SHEET, rows, FIELDS)
    print(f"{len(rows)} clips. Fill in {SHEET.relative_to(ROOT)}, then run without --clips.")


def compare(row: dict) -> dict[str, bool | None]:
    """One sheet row against the targets. None means the cell is not filled in yet."""
    result: dict[str, bool | None] = {}
    for f in EAR:
        answer = row[f].strip().lower()
        if answer not in ("y", "n", ""):
            place = f"{SHEET.name}, track {row['jamendo_id']}"
            raise SystemExit(f"{place}: {f} must be y or n, not {answer!r}")
        result[f] = answer == "y" if answer else None
    bpm, key = row["mixxx_bpm"].strip().replace(",", "."), row["mixxx_key"].strip()
    try:
        result["bpm"] = abs(float(row["bpm"]) - float(bpm)) <= 1 if bpm else None
        result["key"] = camelot_distance(row["camelot"], to_camelot(key)) <= 1 if key else None
    except ValueError as e:
        raise SystemExit(f"{SHEET.name}, track {row['jamendo_id']}: {e}") from None
    return result


def tempo_note(row: dict) -> str:
    """Says when we are at half or double Mixxx's tempo (fixed in TEMPO_RANGES)."""
    ours, theirs = float(row["bpm"]), float(row["mixxx_bpm"].replace(",", ".") or 0)
    if theirs and abs(ours * 2 - theirs) <= 2:
        return "half tempo"
    if theirs and abs(ours / 2 - theirs) <= 1:
        return "double tempo"
    return ""


def verdict(answers: list[bool | None], need: float) -> str:
    """PASS or FAIL over all tracks, or TODO while some cells are still empty."""
    if not answers or None in answers:
        return "TODO"
    return "PASS" if sum(answers) / len(answers) >= need else "FAIL"


def report() -> None:
    if not SHEET.exists():
        raise SystemExit("No sheet yet. Run `make analyse-check` first.")
    rows = read_csv(SHEET)
    results = [compare(r) for r in rows]
    print(f"{'track':>8} {'genre':7} {'ours':>7} {'mixxx':>7}  {'key':>4} {'mixxx':>5}  ear")
    for r in rows:
        print(
            f"{r['jamendo_id']:>8} {r['genre_group']:7} {r['bpm']:>7} {r['mixxx_bpm'] or '-':>7}  "
            f"{r['camelot']:>4} {r['mixxx_key'] or '-':>5}  "
            f"{r['beats_ok'] or '-'}/{r['downbeats_ok'] or '-'}  {tempo_note(r)}"
        )
    print()
    for name, field, need in [
        ("beats on time (9 of 10)", "beats_ok", 0.9),
        ("downbeats on the one (9 of 10)", "downbeats_ok", 0.9),
        ("BPM within 1 of Mixxx (9 of 10)", "bpm", 0.9),
        ("key same or neighbour (7 of 10)", "key", 0.7),
    ]:
        answers = [r[field] for r in results]
        print(f"  {verdict(answers, need)}  {name}: {answers.count(True)}/{len(answers)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--clips", action="store_true", help="write the clips and the sheet")
    args = ap.parse_args()
    if args.clips:
        make_clips()
    else:
        report()


if __name__ == "__main__":
    main()
