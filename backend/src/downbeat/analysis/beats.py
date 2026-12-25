"""Beats and downbeats with Beat This! (Foscarin et al., ISMIR 2024), plus a tempo octave fix.

Beat trackers sometimes lock on to half or double the real tempo. Each genre has a usual
tempo range, so a result outside it is halved or doubled. The ranges are our own values.
ml/scripts/analyse_check.py compares the result with Mixxx.
"""

from dataclasses import dataclass
from functools import cache

import numpy as np

from downbeat.analysis.grid import typical_step

TEMPO_RANGES = {  # BPM, lowest and highest we accept before halving or doubling
    "edm": (110, 150),
    "pop": (80, 140),
    "hiphop": (70, 115),
    "rnb": (60, 140),
    "latin": (80, 130),
}
DEFAULT_RANGE = (75, 150)  # tracks with no genre (user uploads)


@dataclass
class Beats:
    beats: np.ndarray  # beat times in seconds
    downbeats: np.ndarray  # downbeat times in seconds (a subset of the beats)
    octave_fix: str  # "none", "doubled" or "halved"


def default_device() -> str:
    import torch

    return "mps" if torch.backends.mps.is_available() else "cpu"


@cache
def _model(device: str):
    from beat_this.inference import Audio2Beats

    # dbn=False: the plain peak picking from the paper, no extra HMM post-processing.
    return Audio2Beats(checkpoint_path="final0", device=device, dbn=False)


def track_beats(
    mono: np.ndarray, sr: int, genre_group: str | None = None, device: str = "cpu"
) -> Beats:
    beats, downbeats = _model(device)(mono, sr)
    bpm_range = TEMPO_RANGES.get(genre_group or "", DEFAULT_RANGE)
    return fix_octave(np.asarray(beats, float), np.asarray(downbeats, float), bpm_range)


def fix_octave(beats: np.ndarray, downbeats: np.ndarray, bpm_range: tuple[int, int]) -> Beats:
    if len(beats) < 2:
        return Beats(beats, downbeats, "none")
    low, high = bpm_range
    step = typical_step(beats)
    bpm = 60 / step

    if bpm < low and bpm * 2 <= high:
        # Half time: add a beat between every two beats, and a downbeat between every two
        # downbeats (the tracker's "bar" was really two bars).
        beats = np.sort(np.concatenate([beats, (beats[:-1] + beats[1:]) / 2]))
        if len(downbeats) >= 2:
            # The new downbeat goes on the beat nearest the middle, which is the 5th beat.
            middles = (downbeats[:-1] + downbeats[1:]) / 2
            middles = beats[np.abs(beats - middles[:, None]).argmin(axis=1)]
            downbeats = np.sort(np.concatenate([downbeats, middles]))
        return Beats(beats, downbeats, "doubled")

    if bpm > high and bpm / 2 >= low:
        # Double time: keep every other beat, counted from the downbeat before it, so a
        # missed beat can't push the rest of the track on to the off-beat.
        starts = downbeats if len(downbeats) else beats[:1]
        last_start = starts[np.searchsorted(starts, beats, side="right").clip(1) - 1]
        keep = np.round((beats - last_start) / step) % 2 == 0
        # Keep every other bar, counted by position, so a missed downbeat can't shift the bars.
        bar = np.concatenate([[0], np.cumsum(np.round(np.diff(downbeats) / (4 * step)))])
        return Beats(beats[keep], downbeats[bar[: len(downbeats)] % 2 == 0], "halved")

    return Beats(beats, downbeats, "none")
