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
from _common import DATA, MANIFESTS, ROOT, read_csv, write_csv

from downbeat.analysis import load
from downbeat.analysis.audio import decode
from downbeat.analysis.key import camelot_distance, to_camelot

ANALYSED = DATA / "analysis" / "jamendo"
CLIPS = DATA / "checks"
SHEET = MANIFESTS / "analysis_check.csv"
CLIP_S = 30.0
FIELDS = [
    "jamendo_id", "genre_group", "name", "bpm", "camelot", "steady_tempo", "clip",
    "beats_ok", "downbeats_ok", "mixxx_bpm", "mixxx_key", "notes",
]  # fmt: skip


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
            "camelot": analysis.camelot,
            "steady_tempo": "y" if analysis.steady_tempo else "n",
            "clip": str(clip.relative_to(ROOT)),
        }
        for f in ("beats_ok", "downbeats_ok", "mixxx_bpm", "mixxx_key", "notes"):
            row[f] = old.get(track_id, {}).get(f, "")  # keep what was already filled in
        rows.append(row)
        print(f"  {clip.relative_to(ROOT)}")
    write_csv(SHEET, rows, FIELDS)
    print(f"{len(rows)} clips. Fill in {SHEET.relative_to(ROOT)}, then run without --clips.")


def report() -> None:
    rows = read_csv(SHEET)
    beats_ok = downbeats_ok = bpm_ok = key_ok = checked_bpm = checked_key = 0
    print(f"{'track':>8} {'genre':7} {'ours':>7} {'mixxx':>7}  {'key':>4} {'mixxx':>5}  ear")
    for r in rows:
        ours = float(r["bpm"])
        line = f"{r['jamendo_id']:>8} {r['genre_group']:7} {ours:7.2f} "
        if r["mixxx_bpm"]:
            theirs = float(r["mixxx_bpm"])
            checked_bpm += 1
            bpm_ok += abs(ours - theirs) <= 1
            line += f"{theirs:7.2f}"
        else:
            line += f"{'-':>7}"
        line += f"  {r['camelot']:>4} "
        if r["mixxx_key"]:
            theirs = to_camelot(r["mixxx_key"])
            checked_key += 1
            key_ok += camelot_distance(r["camelot"], theirs) <= 1
            line += f"{theirs:>5}"
        else:
            line += f"{'-':>5}"
        beats_ok += r["beats_ok"].lower() == "y"
        downbeats_ok += r["downbeats_ok"].lower() == "y"
        print(f"{line}  {r['beats_ok'] or '-'}/{r['downbeats_ok'] or '-'}")

    n = len(rows)
    targets = {
        "beats on time (9 of 10)": (beats_ok, n, 0.9),
        "downbeats on the one": (downbeats_ok, n, 0.9),
        "BPM within 1 of Mixxx (9 of 10)": (bpm_ok, checked_bpm, 0.9),
        "key same or neighbour (7 of 10)": (key_ok, checked_key, 0.7),
    }
    print()
    for name, (ok, total, need) in targets.items():
        passed = total > 0 and ok / total >= need
        print(f"  {'PASS' if passed else 'FAIL'}  {name}: {ok}/{total}")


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
