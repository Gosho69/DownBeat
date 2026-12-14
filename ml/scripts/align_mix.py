"""Align a DJ mix to its source tracks and cut out the transitions.

Method (Kim et al., ISMIR 2020, "A computational analysis of real-world DJ mixes using
mix-to-track subsequence alignment"):
  1. Beat-track the mix and every track (Beat This!, or librosa as a fallback).
  2. Average chroma and MFCC features per beat. Working per beat makes the alignment
     independent of the DJ's tempo change.
  3. For each track, run subsequence DTW against the whole mix. Try all 12 key shifts of the
     chroma (DJs sometimes use key lock or pitch) and keep the cheapest.
  4. Match rate = share of diagonal steps in the path. Below 0.4 the match is not trusted.
  5. The part of the path where the track plays straight for 32+ beats tells where the track
     is in the mix. Where track A's part ends after track B's begins, that overlap is the
     transition. Cue-out of A and cue-in of B come from the same path.

Outputs:
    data/mixotic/align/<mix>.json             per-track alignment (gitignored)
    ml/data/manifests/mixotic_transitions.csv one row per transition (in git)

Usage (from backend/):
    uv run python ../ml/scripts/align_mix.py --mixes 1-10
    uv run python ../ml/scripts/align_mix.py --mix-file mix.mp3 --tracks a.mp3 b.mp3  # any mix
"""

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import librosa
import numpy as np
from _common import DATA, MANIFESTS, ROOT, parse_range, read_csv, write_csv

SR = 22050
HOP = 512
MIN_PLAYED = 0.6  # share of straight (diagonal) steps inside the part the DJ played
MIN_RUN = 32  # beats of straight playback that count as "the track is playing"
FIELDS = [
    "mix", "position_a", "position_b", "trusted", "mix_start_s", "mix_end_s", "length_beats",
    "kind", "cue_out_a_s", "cue_in_b_s", "tempo_ratio_a", "tempo_ratio_b", "key_shift_a",
    "key_shift_b", "match_a", "match_b",
]  # fmt: skip


def beats_of(y: np.ndarray, path: Path, tracker: str, device: str) -> np.ndarray:
    """Beat times in seconds."""
    if tracker == "beat_this":
        from beat_this.inference import Audio2Beats

        if not hasattr(beats_of, "_model"):
            beats_of._model = Audio2Beats(checkpoint_path="final0", device=device, dbn=False)
        # Pass the audio librosa already decoded, so Beat This! never opens the file itself.
        beats, _downbeats = beats_of._model(y, SR)
        return np.asarray(beats, dtype=float)
    _tempo, frames = librosa.beat.beat_track(y=y, sr=SR, hop_length=HOP)
    return librosa.frames_to_time(frames, sr=SR, hop_length=HOP)


@dataclass
class Features:
    beats: np.ndarray  # beat times (s)
    chroma: np.ndarray  # 12 x n_beats, L2-normalised
    mfcc: np.ndarray  # 19 x n_beats


def fix_octave(beats: np.ndarray, ref_ibi: float | None) -> np.ndarray:
    """Beat trackers sometimes find half or double the tempo. Bring the track's beat grid to
    the same level as the mix's, otherwise per-beat features can't line up."""
    if ref_ibi is None or len(beats) < 4:
        return beats
    ratio = np.median(np.diff(beats)) / ref_ibi
    if ratio > 1.5:  # track grid is half-time: add the beats in between
        mids = (beats[:-1] + beats[1:]) / 2
        return np.sort(np.concatenate([beats, mids]))
    if ratio < 0.67:  # track grid is double-time: keep every other beat
        return beats[::2]
    return beats


def features(path: Path, tracker: str, device: str, ref_ibi: float | None = None) -> Features:
    y, _ = librosa.load(path, sr=SR, mono=True)
    beats = fix_octave(beats_of(y, path, tracker, device), ref_ibi)
    frames = librosa.time_to_frames(beats, sr=SR, hop_length=HOP)
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=HOP)
    mfcc = librosa.feature.mfcc(y=y, sr=SR, hop_length=HOP, n_mfcc=20)[1:]
    # One column per beat interval (sync adds a column before the first beat; drop it).
    chroma = librosa.util.sync(chroma, frames, aggregate=np.mean)[:, 1:]
    mfcc = librosa.util.sync(mfcc, frames, aggregate=np.mean)[:, 1:]
    chroma = librosa.util.normalize(chroma, norm=2, axis=0)
    return Features(beats=beats, chroma=chroma, mfcc=mfcc)


def cosine_dist(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a = librosa.util.normalize(a, norm=2, axis=0)
    b = librosa.util.normalize(b, norm=2, axis=0)
    return 1.0 - a.T @ b


@dataclass
class TrackAlignment:
    position: int
    file: str
    match_rate: float  # diagonal share of the whole path (Kim et al.); low when only part is played
    played_rate: float  # diagonal share inside the played part: the quality check we use
    played_beats: int  # length of the played part in mix beats
    key_shift: int  # semitones the track's chroma was rolled to match the mix
    cost: float
    mix_in_beat: int  # first mix beat of straight playback (-1 if none)
    mix_out_beat: int
    mix_in_s: float
    mix_out_s: float
    track_in_s: float  # where in the track the DJ brought it in (cue-in)
    track_out_s: float  # where in the track the DJ took it out (cue-out)
    tempo_ratio: float  # mix tempo / original track tempo while playing


def diagonal_runs(path: np.ndarray) -> list[tuple[int, int]]:
    """Index ranges [start, end] in `path` where both axes advance by one each step."""
    steps = np.diff(path, axis=0)
    diag = (steps[:, 0] == 1) & (steps[:, 1] == 1)
    runs, start = [], None
    for i, d in enumerate(diag):
        if d and start is None:
            start = i
        elif not d and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(diag)))
    return runs


EDGE_WIN = 8  # beats looked at per step when following a fade
EDGE_MIN = 0.5  # share of straight steps still counted as "the track is audible"


def extend_edges(diag: np.ndarray, i0: int, i1: int) -> tuple[int, int]:
    """Follow the path out of the clean part while it stays mostly straight.

    During a blend the other track and the EQ make the match noisy, so the long clean runs
    stop early and the overlap looks like a cut. A fading track still lines up most of the
    time, so we keep extending in steps of EDGE_WIN beats while at least half are straight.
    """
    while i0 - EDGE_WIN >= 0 and np.mean(diag[i0 - EDGE_WIN : i0]) >= EDGE_MIN:
        i0 -= EDGE_WIN
    while i1 + EDGE_WIN <= len(diag) and np.mean(diag[i1 : i1 + EDGE_WIN]) >= EDGE_MIN:
        i1 += EDGE_WIN
    return i0, i1


def window(mix: Features, start: int, end: int) -> Features:
    """The mix between beat `start` and beat `end` (feature columns start..end-1)."""
    return Features(
        beats=mix.beats[start : end + 1],
        chroma=mix.chroma[:, start:end],
        mfcc=mix.mfcc[:, start:end],
    )


def trusted_track(r: "TrackAlignment") -> bool:
    return r.mix_in_beat >= 0 and r.played_beats >= MIN_RUN and r.played_rate >= MIN_PLAYED


def align_track(
    track: Features, mix: Features, mfcc_mix_norm, position: int, file: str, offset: int = 0
):
    """Align one track to `mix` (the whole mix, or a window of it starting at beat `offset`)."""
    if track.chroma.shape[1] >= mix.chroma.shape[1]:
        # The track is longer than the mix part searched (e.g. the source file is a whole
        # album or another mix). Subsequence DTW needs the shorter sequence first: no match.
        return TrackAlignment(position, file, 0.0, 0.0, 0, 0, 1.0, -1, -1, 0.0, 0.0, 0.0, 0.0,
                              float("nan"))  # fmt: skip
    mean, std = mfcc_mix_norm
    mfcc_cost = cosine_dist((track.mfcc - mean) / std, (mix.mfcc - mean) / std) / 2.0
    best = None
    for shift in range(12):
        chroma_cost = cosine_dist(np.roll(track.chroma, shift, axis=0), mix.chroma)
        cost_matrix = 0.5 * chroma_cost + 0.5 * mfcc_cost
        acc, wp = librosa.sequence.dtw(C=cost_matrix, subseq=True, backtrack=True)
        wp = wp[::-1]  # (track_beat, mix_beat), ascending
        cost = float(acc[-1, wp[-1, 1]] / len(wp))
        if best is None or cost < best[0]:
            best = (cost, shift, wp)
    cost, shift, wp = best

    steps = np.diff(wp, axis=0)
    diag = (steps[:, 0] == 1) & (steps[:, 1] == 1)
    match_rate = float(np.mean(diag))
    long_runs = [r for r in diagonal_runs(wp) if r[1] - r[0] >= MIN_RUN]
    if long_runs:
        i0, i1 = long_runs[0][0], long_runs[-1][1]
    else:
        i0, i1 = 0, len(wp) - 1
    # DTW must map the WHOLE track, so the parts the DJ skipped become non-diagonal steps
    # outside [i0, i1]. Judge the alignment only on the part that was played.
    played_rate = float(np.mean(diag[i0:i1])) if i1 > i0 else 0.0
    if long_runs:
        i0, i1 = extend_edges(diag, i0, i1)
    t_in, m_in = wp[i0]
    t_out, m_out = wp[i1]

    # Tempo ratio: track beat spacing vs mix beat spacing over the playing part.
    t_ibi = np.median(np.diff(track.beats[t_in : t_out + 2])) if t_out > t_in else np.nan
    m_ibi = np.median(np.diff(mix.beats[m_in : m_out + 2])) if m_out > m_in else np.nan
    ratio = float(t_ibi / m_ibi) if m_ibi and not np.isnan(m_ibi) else float("nan")

    def bt(beats, i):
        return float(beats[min(i, len(beats) - 1)])

    return TrackAlignment(
        position=position,
        file=file,
        match_rate=round(match_rate, 3),
        played_rate=round(played_rate, 3),
        played_beats=int(m_out - m_in) if long_runs else 0,
        key_shift=int(shift if shift <= 6 else shift - 12),
        cost=round(cost, 4),
        mix_in_beat=int(m_in + offset) if long_runs else -1,
        mix_out_beat=int(m_out + offset) if long_runs else -1,
        mix_in_s=round(bt(mix.beats, m_in), 2),
        mix_out_s=round(bt(mix.beats, m_out), 2),
        track_in_s=round(bt(track.beats, t_in), 2),
        track_out_s=round(bt(track.beats, t_out), 2),
        tempo_ratio=round(ratio, 4),
    )


def longest_in_order(rows: list[TrackAlignment]) -> dict[int, TrackAlignment]:
    """Largest subset (in playlist order) whose start times in the mix also increase."""
    best: list[list[TrackAlignment]] = []
    for r in rows:
        chain = max((c for c in best if c[-1].mix_in_s < r.mix_in_s), key=len, default=[])
        best.append(chain + [r])
    top = max(best, key=len, default=[])
    return {r.position: r for r in top}


def transitions(mix_id: str, tracks: list[TrackAlignment], mix: Features) -> list[dict]:
    rows = []
    for a, b in zip(tracks, tracks[1:], strict=False):
        trusted = trusted_track(a) and trusted_track(b)
        trusted = trusted and b.position == a.position + 1  # a track between them is missing
        # The playlist order must hold: B must start after A started and before A's end + 2 min.
        # A wrong source file (another song by the same artist) usually breaks this.
        trusted = trusted and a.mix_in_s < b.mix_in_s < a.mix_out_s + 120
        length_beats = a.mix_out_beat - b.mix_in_beat if trusted else ""
        rows.append(
            {
                "mix": mix_id,
                "position_a": a.position,
                "position_b": b.position,
                "trusted": int(trusted),
                "mix_start_s": b.mix_in_s,  # B comes in
                "mix_end_s": a.mix_out_s,  # A is gone
                "length_beats": length_beats,
                # Short or negative overlap: a cut, or a fade too short for the 32-beat rule to see.
                "kind": ("" if not trusted else "blend" if length_beats > 0 else "cut_or_short"),
                "cue_out_a_s": a.track_out_s,
                "cue_in_b_s": b.track_in_s,
                "tempo_ratio_a": a.tempo_ratio,
                "tempo_ratio_b": b.tempo_ratio,
                "key_shift_a": a.key_shift,
                "key_shift_b": b.key_shift,
                "match_a": a.played_rate,
                "match_b": b.played_rate,
            }
        )
    return rows


def align(mix_id: str, mix_path: Path, track_paths: list[tuple[int, Path]], args) -> list[dict]:
    print(f"Mix {mix_id}: {mix_path.name}, {len(track_paths)} tracks")
    mix = features(mix_path, args.beats, args.device)
    norm = (mix.mfcc.mean(axis=1, keepdims=True), mix.mfcc.std(axis=1, keepdims=True) + 1e-6)
    ref_ibi = float(np.median(np.diff(mix.beats)))
    feats: dict[int, tuple[Path, Features]] = {}
    for pos, p in track_paths:
        try:
            tr = features(p, args.beats, args.device, ref_ibi=ref_ibi)
        except Exception as err:
            print(f"  {pos:>2} SKIPPED, cannot read {p.name}: {type(err).__name__}")
            continue
        if tr.chroma.shape[1] < MIN_RUN:
            print(f"  {pos:>2} SKIPPED, too short or no beats found: {p.name}")
            continue
        feats[pos] = (p, tr)

    # Pass 1: each track against the whole mix.
    res = {pos: align_track(tr, mix, norm, pos, str(p)) for pos, (p, tr) in feats.items()}

    # Anchors: good matches that also keep the playlist order (longest increasing run of
    # start times). Repetitive techno can match a wrong place; order catches that.
    good = [r for r in sorted(res.values(), key=lambda r: r.position) if trusted_track(r)]
    anchors = longest_in_order(good)

    # Pass 2: every other track is searched again, but only between its neighbour anchors.
    n_beats = mix.chroma.shape[1]
    for pos, (p, tr) in feats.items():
        if pos in anchors:
            continue
        before = [a for a in anchors.values() if a.position < pos]
        after = [a for a in anchors.values() if a.position > pos]
        start = max(before, key=lambda a: a.position).mix_in_beat if before else 0
        end = min(after, key=lambda a: a.position).mix_out_beat if after else n_beats
        if end - start > MIN_RUN:
            r2 = align_track(tr, window(mix, start, end), norm, pos, str(p), offset=start)
            if r2.played_rate >= res[pos].played_rate or not trusted_track(res[pos]):
                res[pos] = r2

    results = [res[pos] for pos in sorted(res)]
    for r in results:
        flag = "ok" if trusted_track(r) else "LOW"
        name = Path(r.file).name[:40]
        print(f"  {r.position:>2} played {r.played_rate:.2f} {flag:3s} key {r.key_shift:+d} "
              f"in {r.mix_in_s:7.1f}s out {r.mix_out_s:7.1f}s  {name}")  # fmt: skip
    out = DATA / "mixotic" / "align" / f"{mix_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps([asdict(r) for r in results], indent=1), encoding="utf-8")
    return transitions(mix_id, results, mix)


def mixotic_inputs(numbers: list[int]):
    mixes = {int(m["number"]): m for m in read_csv(MANIFESTS / "mixotic_mixes.csv")}
    sources = read_csv(MANIFESTS / "mixotic_sources.csv")
    for n in numbers:
        if n not in mixes:  # some numbers were never released (e.g. 016, 035)
            continue
        mix_path = DATA / "mixotic" / "mixes" / mixes[n]["file"]
        tracks = [
            (int(s["position"]), ROOT / s["file"])
            for s in sources
            if int(s["mix_number"]) == n and s["status"] == "found" and s.get("file")
        ]
        tracks = [(p, f) for p, f in sorted(tracks) if f.exists()]
        if not mix_path.exists() or len(tracks) < 2:
            print(f"Mix {n}: skipped (mix file or at least 2 source tracks missing)")
            continue
        yield f"{n:03d}", mix_path, tracks


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--mixes", help="Mixotic mix numbers, e.g. 1-10")
    ap.add_argument("--mix-file", type=Path, help="any mix file (with --tracks)")
    ap.add_argument("--tracks", type=Path, nargs="*", help="its tracks, in playing order")
    ap.add_argument("--beats", choices=["beat_this", "librosa"], default="beat_this")
    ap.add_argument("--device", default="cpu", help="cpu or mps (Beat This! only)")
    ap.add_argument("--redo", action="store_true", help="align mixes again that are already done")
    args = ap.parse_args()

    rows: list[dict] = []
    if args.mix_file:
        tracks = list(enumerate(args.tracks or [], 1))
        rows = align(args.mix_file.stem, args.mix_file, tracks, args)
        out = DATA / "align_custom.csv"
        write_csv(out, rows)
        print(f"Saved {out}")
        return
    if not args.mixes:
        ap.error("give --mixes or --mix-file")

    out = MANIFESTS / "mixotic_transitions.csv"
    for mix_id, mix_path, tracks in mixotic_inputs(parse_range(args.mixes)):
        done = out.exists() and any(r["mix"] == mix_id for r in read_csv(out))
        if done and not args.redo:
            print(f"Mix {mix_id}: already aligned, skipping (use --redo to run it again)")
            continue
        try:
            new = align(mix_id, mix_path, tracks, args)
        except Exception as err:
            print(f"Mix {mix_id}: skipped (could not process the mix: {type(err).__name__}: {err})")
            continue
        # Save after every mix, so a crash never loses finished mixes.
        rows = [r for r in read_csv(out) if r["mix"] != mix_id] if out.exists() else []
        rows = sorted(rows + new, key=lambda r: (r["mix"], int(r["position_a"])))
        write_csv(out, rows, FIELDS)
    rows = read_csv(out) if out.exists() else []
    trusted = sum(int(r["trusted"]) for r in rows)
    print(f"Transitions: {len(rows)}, trusted: {trusted}. Saved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
