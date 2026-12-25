"""Check sections, vocals and previews by ear.

Step 1 (after `make analyse N=20`):
    uv run python ../ml/scripts/sections_check.py --clips
  Writes each song to data/checks/sections/ with a double beep at every section start, and
  the sheet ml/data/manifests/sections_check.csv with one row per section. Fill in y or n:
    boundary_ok  does something change in the song within one bar of the beep?
    vocals_ok    is the "vocals" column right for this section?
    label_ok     would you call the section that too? (no target, only recorded)
    preview_ok   first row of each song: does the preview start at a good moment?
                 The previews are in data/previews/jamendo/.

Step 2 (after filling the sheet):
    uv run python ../ml/scripts/sections_check.py

The songs are the ones from the beat check, plus every analysed track that Jamendo tags as
instrumental, because the vocal check needs songs without vocals.
"""

import argparse
from pathlib import Path

import numpy as np
import soundfile as sf
from _common import DATA, MANIFESTS, ROOT, keep_old_sheet, read_csv, write_csv
from analyse_check import ANALYSED, click, verdict

from downbeat.analysis import Analysis, load
from downbeat.analysis.audio import decode
from downbeat.analysis.bars import has_vocals

CLIPS = DATA / "checks" / "sections"
SHEET = MANIFESTS / "sections_check.csv"
MIN_VOCAL_SHARE = 0.25  # a section has vocals if at least a quarter of its bars do
SHOWN = ["jamendo_id", "genre_group", "name", "section", "start", "label", "vocals"]
ANSWERS = ["boundary_ok", "vocals_ok", "label_ok", "preview_ok"]
FIELDS = [*SHOWN, *ANSWERS, "notes"]
NOT_ASKED = "-"


def minutes(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def write_clip(analysis: Analysis, path: Path) -> None:
    audio = decode(analysis.file)
    mix = audio.mono * 0.6
    beep = click(audio.sr, 1500, 0.6)
    for section in analysis.sections:
        for delay in (0.0, 0.1):
            i = int((section.start_s + delay) * audio.sr)
            n = min(len(beep), len(mix) - i)
            mix[i : i + n] += beep[:n]
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, np.clip(mix, -1, 1), audio.sr)


def section_rows(track_id: str, name: str, analysis: Analysis) -> list[dict]:
    vocals = has_vocals(analysis.bar_levels)
    rows = []
    for i, s in enumerate(analysis.sections):
        share = vocals[s.first_bar : s.first_bar + s.n_bars].mean()
        row = {
            "jamendo_id": track_id,
            "genre_group": analysis.genre_group,
            "name": name,
            "section": str(i + 1),
            "start": minutes(s.start_s),
            "label": s.label,
            "vocals": "y" if share >= MIN_VOCAL_SHARE else "n",
        }
        row |= dict.fromkeys([*ANSWERS, "notes"], "")
        # The first section always starts at 0:00, and there is one preview per song.
        row["boundary_ok" if i == 0 else "preview_ok"] = NOT_ASKED
        rows.append(row)
    return rows


def keep_answers(rows: list[dict], old: list[dict]) -> None:
    """Copy earlier answers to rows that still show the same section."""
    before = {tuple(r[f] for f in SHOWN): r for r in old}
    for row in rows:
        same = before.get(tuple(row[f] for f in SHOWN))
        if same:
            row |= {f: same[f] for f in [*ANSWERS, "notes"]}


def make_clips() -> None:
    tracks = {t["jamendo_id"]: t for t in read_csv(MANIFESTS / "jamendo_tracks.csv")}
    checked = {r["jamendo_id"]: r for r in read_csv(MANIFESTS / "analysis_check.csv")}
    rows = []
    for path in sorted(ANALYSED.glob("*.json")):
        track = tracks.get(path.stem, {})
        if path.stem not in checked and track.get("vocalinstrumental") != "instrumental":
            continue
        analysis = load(path)
        if not analysis.sections:
            print(f"  {path.stem}: no sections, run `make analyse N=20` first")
            continue
        if path.stem in checked and f"{analysis.bpm:.2f}" != checked[path.stem]["bpm"]:
            print(f"  {path.stem}: BPM changed since the beat check, please look at it")
        clip = CLIPS / f"{path.stem}.wav"
        write_clip(analysis, clip)
        rows += section_rows(path.stem, track.get("name", ""), analysis)
        print(f"  {clip.relative_to(ROOT)}")
    if SHEET.exists():
        keep_answers(rows, read_csv(SHEET))
    keep_old_sheet(SHEET, rows, SHOWN, [*ANSWERS, "notes"])
    write_csv(SHEET, rows, FIELDS)
    print(f"{len(rows)} sections. Fill in {SHEET.relative_to(ROOT)}, then run without --clips.")


def answers(rows: list[dict], field: str) -> list[bool | None]:
    """True, False, or None where the cell is still empty."""
    cells = [(r, r[field].strip().lower()) for r in rows]
    for row, cell in cells:
        if cell not in ("y", "n", "", NOT_ASKED):
            place = f"track {row['jamendo_id']}, section {row['section']}"
            raise SystemExit(f"{SHEET.name}, {place}: {field} must be y or n, not {cell!r}")
    return [cell == "y" if cell else None for _, cell in cells if cell != NOT_ASKED]


def report() -> None:
    if not SHEET.exists():
        raise SystemExit("No sheet yet. Run `make sections-check` first.")
    rows = read_csv(SHEET)
    for name, field, need in [
        ("boundaries within a bar (75 %)", "boundary_ok", 0.75),
        ("vocals yes/no right (85 %)", "vocals_ok", 0.85),
        ("previews start well (75 %)", "preview_ok", 0.75),
        ("labels right (no target)", "label_ok", 0.0),
    ]:
        found = answers(rows, field)
        print(f"  {verdict(found, need)}  {name}: {found.count(True)}/{len(found)}")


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
