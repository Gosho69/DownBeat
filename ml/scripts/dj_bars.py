"""Find which beat of B a real DJ played on which beat of A.

align_mix.py finds the transitions, but follows a fade in steps of 8 beats, so its cue points can
be some beats off. This measures them exactly, for the trusted rows of mixotic_transitions.csv:
  1. Track the beats of the mix, from 100 s before A's end to 100 s after B's start.
  2. Describe every beat of the mix, of A and of B by its mel spectrum in 4 steps.
  3. Compare every 32 beats of the mix with every place in the song. While the song plays, the
     best place moves along with the mix, so "beat of the song - beat of the mix" stays the same.

Outputs:
    data/mixotic/dj_bars.json            the best places, so step 1 to 3 run once (gitignored)
    ml/data/manifests/mixotic_bars.csv   one row per transition where both songs were found:
        beat_a, beat_b   beats of A and B at the moment where B is first clearly heard
        overlap_beats    from there to where A is last clearly heard, negative if A ended before

Usage (from backend/, after `make analyse-all`; about 10 s per transition):
    uv run python ../ml/scripts/dj_bars.py
"""

import json
import time
from collections import Counter

import librosa
import numpy as np
from _common import DATA, MANIFESTS, ROOT, read_csv, write_csv
from analyse_tracks import mixotic_analysis
from training_clips import DJ_BARS, mixotic_rows

from downbeat.analysis import load
from downbeat.analysis.beats import default_device, track_beats

PLACES = DATA / "mixotic" / "dj_bars.json"
SR = 22050
HOP = 256
BANDS = 40
STEPS = 4  # per beat
AROUND_S = 100.0
WINDOW, EVERY = 32, 8  # beats
MIN_SCORE = 0.6  # 1 is the same sound. A window under this doesn't show the song
MIN_WINDOWS = 4  # that must agree on where the song was


def beat_features(y: np.ndarray, beats: np.ndarray) -> np.ndarray:
    """One row per beat: the mel spectrum in each quarter of it."""
    mel = librosa.feature.melspectrogram(y=y, sr=SR, hop_length=HOP, n_mels=BANDS)
    mel = np.log(mel + 1e-4)
    quarters = np.arange((len(beats) - 1) * STEPS + 1) / STEPS
    edges = np.interp(quarters, np.arange(len(beats)), beats) * SR / HOP
    edges = np.clip(edges.astype(int), 0, mel.shape[1] - 1)
    total = np.concatenate([np.zeros((BANDS, 1)), np.cumsum(mel, axis=1)], axis=1)
    ends = np.maximum(edges[1:], edges[:-1] + 1)
    means = (total[:, ends] - total[:, edges[:-1]]) / (ends - edges[:-1])
    return means.T.reshape(len(beats) - 1, -1)


def normalised(windows: np.ndarray) -> np.ndarray:
    """Without the average sound of the window, so an EQ or the volume doesn't matter."""
    windows = windows - windows.mean(axis=-2, keepdims=True)
    return windows / (np.linalg.norm(windows, axis=(-2, -1), keepdims=True) + 1e-9)


def find_places(mix: np.ndarray, song: np.ndarray) -> list[list]:
    """For every window of the mix: [its first beat, beat of the song - beat of the mix, score]."""
    if min(len(mix), len(song)) < WINDOW:
        return []
    windows = np.stack([song[i : i + WINDOW] for i in range(len(song) - WINDOW + 1)])
    windows = normalised(windows).reshape(len(windows), -1)
    found = []
    for i in range(0, len(mix) - WINDOW + 1, EVERY):
        scores = windows @ normalised(mix[i : i + WINDOW]).ravel()
        best = int(scores.argmax())
        found.append([i, best - i, round(float(scores[best]), 3)])
    return found


def measure(row: dict, mix_file: str) -> dict:
    start = max(0.0, float(row["mix_end_s"]) - AROUND_S)
    end = float(row["mix_start_s"]) + AROUND_S
    if end - start < 30:  # the cue points overlap by a lot
        start, end = max(0.0, end - 2 * AROUND_S), start + 2 * AROUND_S
    path = DATA / "mixotic" / "mixes" / mix_file
    y, _ = librosa.load(path, sr=SR, offset=start, duration=end - start)
    beats = track_beats(y, SR, None, default_device()).beats
    mix = beat_features(y, beats)
    places = {"beats": np.round(beats, 3).tolist()}
    for x in "ab":
        song, _ = librosa.load(ROOT / row[x]["file"], sr=SR)
        song_beats = np.array(load(mixotic_analysis(row[x]["file"])).beats)
        places[x] = find_places(mix, beat_features(song, song_beats))
    return places


def shift_of(places: list[list]) -> tuple[int, int, int] | None:
    """Beat of the song - beat of the mix, and the first and last window that show it."""
    clear = [(i, shift) for i, shift, score in places if score >= MIN_SCORE]
    if not clear:
        return None
    shift, n = Counter(shift for _, shift in clear).most_common(1)[0]
    windows = [i for i, s in clear if s == shift]
    return (shift, windows[0], windows[-1]) if n >= MIN_WINDOWS else None


def meeting_point(places: dict) -> dict | str:
    """The beats of A and B that the DJ played together, or why they are not known."""
    a, b = shift_of(places["a"]), shift_of(places["b"])
    if not a or not b:
        return "song not found"
    (shift_a, _, last_a), (shift_b, first_b, _) = a, b
    # A beat that the tracker missed or added between the two would move B against A.
    gaps = np.diff(places["beats"])
    start, end = sorted((last_a + WINDOW // 2, first_b + WINDOW // 2))
    if np.any(np.abs(gaps[start:end] / np.median(gaps) - 1) > 0.25):
        return "beats of the mix unclear"
    return {
        "beat_a": first_b + shift_a,
        "beat_b": first_b + shift_b,
        "overlap_beats": last_a + WINDOW - first_b,
    }


def main() -> None:
    files = {int(m["number"]): m["file"] for m in read_csv(MANIFESTS / "mixotic_mixes.csv")}
    done = json.loads(PLACES.read_text()) if PLACES.exists() else {}
    rows = [r for r in mixotic_rows() if all(mixotic_analysis(r[x]["file"]).exists() for x in "ab")]
    todo = [r for r in rows if f"{r['mix']}/{r['position_a']}" not in done]
    started = time.monotonic()
    for n, row in enumerate(todo, 1):
        done[f"{row['mix']}/{row['position_a']}"] = measure(row, files[int(row["mix"])])
        tmp = PLACES.with_suffix(".tmp")  # rename at the end, so there is never half a file
        tmp.write_text(json.dumps(done))
        tmp.replace(PLACES)
        left = (time.monotonic() - started) / n * (len(todo) - n) / 60
        print(f"[{n}/{len(todo)}] about {left:.0f} min left", flush=True)

    found, left_out = [], Counter()
    for row in rows:
        point = meeting_point(done[f"{row['mix']}/{row['position_a']}"])
        if isinstance(point, str):
            left_out[point] += 1
        else:
            found.append({name: row[name] for name in ("mix", "position_a", "position_b")} | point)
    write_csv(DJ_BARS, found)
    print(f"{len(found)} of {len(rows)} transitions measured, left out: {dict(left_out)}")


if __name__ == "__main__":
    main()
