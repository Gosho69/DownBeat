"""Mixotic pilot: listening clips, listening sheet, and the go/no-go report.

Step 1 (after align_mix.py):
    uv run python ../ml/scripts/pilot_report.py --clips
  Cuts every trusted transition out of its mix (8 s before to 8 s after) into
  data/mixotic/pilot_clips/ and writes ml/data/manifests/mixotic_pilot_listening.csv.
  Listen to each clip and fill the "aligned_ok" column with y or n: "does the new track
  really come in around second 8 of the clip, and is it the right track?"

Step 2 (after listening):
    uv run python ../ml/scripts/pilot_report.py
  Writes ml/reports/mixotic-pilot.md (gitignored) with the go/no-go gate:
    - source tracks found for at least half of the pilot transitions, and
    - at least 60 % of the checked transitions sound correctly aligned.
"""

import argparse
import statistics
from collections import Counter

import numpy as np
import soundfile as sf
from _common import DATA, MANIFESTS, REPORTS, ROOT, keep_old_sheet, read_csv, write_csv

PAD_S = 8.0
LISTEN = MANIFESTS / "mixotic_pilot_listening.csv"
SHOWN = ["mix", "position_a", "length_beats", "kind"]  # an answer only counts for the same clip
ANSWERS = ["aligned_ok", "technique_heard", "notes"]


def export_clips(transitions: list[dict]) -> None:
    import librosa

    mixes = {f"{int(m['number']):03d}": m for m in read_csv(MANIFESTS / "mixotic_mixes.csv")}
    old = {tuple(r[f] for f in SHOWN): r for r in read_csv(LISTEN)} if LISTEN.exists() else {}
    rows = []
    for t in transitions:
        if t["trusted"] != "1":
            continue
        path = DATA / "mixotic" / "mixes" / mixes[t["mix"]]["file"]
        start = max(0.0, float(t["mix_start_s"]) - PAD_S)
        end = max(float(t["mix_end_s"]), float(t["mix_start_s"])) + PAD_S
        y, sr = librosa.load(path, sr=None, mono=False, offset=start, duration=end - start)
        clip = DATA / "mixotic" / "pilot_clips" / f"{t['mix']}_{int(t['position_a']):02d}.wav"
        clip.parent.mkdir(parents=True, exist_ok=True)
        sf.write(clip, np.atleast_2d(y).T, sr)
        prev = old.get(tuple(t[f] for f in SHOWN), {})
        rows.append(
            {
                "mix": t["mix"],
                "position_a": t["position_a"],
                "clip": str(clip.relative_to(ROOT)),
                "length_beats": t["length_beats"],
                "kind": t["kind"],
                "aligned_ok": prev.get("aligned_ok", ""),  # y / n, filled by ear
                "technique_heard": prev.get("technique_heard", ""),  # e.g. eq_blend, cut
                "notes": prev.get("notes", ""),
            }
        )
    keep_old_sheet(LISTEN, rows, SHOWN, ANSWERS)
    write_csv(LISTEN, rows)
    print(f"{len(rows)} clips in data/mixotic/pilot_clips/. Fill in {LISTEN.relative_to(ROOT)}")


def report(transitions: list[dict], sources: list[dict]) -> None:
    pilot_mixes = sorted({t["mix"] for t in transitions})
    srcs = [s for s in sources if f"{int(s['mix_number']):03d}" in pilot_mixes]
    found = {
        (f"{int(s['mix_number']):03d}", int(s["position"])) for s in srcs if s["status"] == "found"
    }
    by_mix = Counter(f"{int(s['mix_number']):03d}" for s in srcs)
    listed_transitions = sum(max(0, n - 1) for n in by_mix.values())
    with_sources = sum(
        1
        for s in srcs
        if (f"{int(s['mix_number']):03d}", int(s["position"])) in found
        and (f"{int(s['mix_number']):03d}", int(s["position"]) + 1) in found
    )
    trusted = [t for t in transitions if t["trusted"] == "1"]
    lengths = [int(t["length_beats"]) for t in trusted if t["kind"] == "blend"]
    near_32 = sum(1 for n in lengths if min(n % 32, 32 - n % 32) <= 4)

    listened = read_csv(LISTEN) if LISTEN.exists() else []
    checked = [r for r in listened if r["aligned_ok"].strip().lower() in {"y", "n"}]
    ok = sum(r["aligned_ok"].strip().lower() == "y" for r in checked)

    share_sources = with_sources / listed_transitions if listed_transitions else 0.0
    share_ok = ok / len(checked) if checked else None
    gate1 = share_sources >= 0.5
    gate2 = share_ok is not None and share_ok >= 0.6

    lines = [
        "# Mixotic pilot: go/no-go",
        "",
        f"Mixes in pilot: {len(pilot_mixes)} ({', '.join(pilot_mixes)})",
        f"Listed transitions: {listed_transitions}",
        f"Transitions with both source tracks found: {with_sources} ({share_sources:.0%})",
        f"Transitions trusted by alignment (both tracks match): {len(trusted)}",
        "",
        "## Gate",
        "",
        "| Check | Target | Result | Pass |",
        "|---|---|---|---|",
        f"| Source tracks found | >= 50 % of transitions | {share_sources:.0%} | {'yes' if gate1 else 'no'} |",  # noqa: E501
        f"| Aligned correctly by ear | >= 60 % of checked | "
        f"{'not checked yet' if share_ok is None else f'{share_ok:.0%} of {len(checked)}'} | "
        f"{'yes' if gate2 else 'no'} |",
        "",
        f"**Decision: {'GO, continue with Option A' if gate1 and gate2 else 'NOT YET / NO-GO'}**",
        "",
        "## Alignment details",
        "",
    ]
    if lengths:
        lines += [
            f"Blend length (beats): median {statistics.median(lengths):.0f}, "
            f"min {min(lengths)}, max {max(lengths)}",
            f"Blends within 4 beats of a multiple of 32: {near_32}/{len(lengths)} "
            "(Kim et al. found this is typical for real DJs)",
        ]
    kinds = Counter(t["kind"] for t in trusted)
    lines += [f"Kinds: {dict(kinds)}", ""]
    if checked:
        heard = Counter(r["technique_heard"] or "not noted" for r in checked)
        lines += [f"Techniques heard: {dict(heard)}", ""]
    out = REPORTS / "mixotic-pilot.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"Saved {out.relative_to(ROOT)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--clips", action="store_true", help="export listening clips and sheet")
    args = ap.parse_args()
    transitions = read_csv(MANIFESTS / "mixotic_transitions.csv")
    if args.clips:
        export_clips(transitions)
    else:
        report(transitions, read_csv(MANIFESTS / "mixotic_sources.csv"))


if __name__ == "__main__":
    main()
