"""Beat grid: BPM, offset, bars and phrases from the tracked beats.

Most dance music has a fixed tempo, so the beats lie on a straight line:
    time of beat n = offset + n * seconds_per_beat
numpy.polyfit finds the line that fits the tracked beats best (least squares). Its slope
gives the BPM and the grid fills any beat the tracker missed.

Pop, R&B and Latin tracks with a live drummer can drift. If the tracked beats sit more than
STEADY_MAX_MS away from the line (median), the track is marked as not steady and keeps the
tracked beats instead of the straight grid.
"""

from dataclasses import dataclass

import numpy as np

STEADY_MAX_MS = 30.0  # median distance from the line; tuned by the week 3 ear check
BEATS_PER_BAR = 4
BARS_PER_PHRASE = 8
MIN_BEATS = 16


@dataclass
class Grid:
    bpm: float
    offset_s: float  # time of beat 0 on the line
    steady: bool
    error_ms: float  # median distance of the tracked beats from the line
    beats: np.ndarray  # the beat times we use: the line if steady, else the tracked beats
    bar_phase: int  # which of every 4 beats is the downbeat
    bars: np.ndarray  # bar start times
    phrases: np.ndarray  # phrase start times (every 8 bars from the first bar)
    downbeat_agreement: float  # share of tracked downbeats that land on our bar starts


def beat_numbers(beats: np.ndarray) -> np.ndarray:
    """Number each beat by how many typical beat lengths it is from the first one.

    Counting like this (instead of 0, 1, 2, ...) keeps the numbering right when the tracker
    misses a beat, for example in a quiet breakdown.
    """
    step = np.median(np.diff(beats))
    return np.round((beats - beats[0]) / step).astype(int)


def fit_grid(beats: np.ndarray, downbeats: np.ndarray) -> Grid:
    if len(beats) < MIN_BEATS:
        raise ValueError(f"only {len(beats)} beats found, need at least {MIN_BEATS}")

    n = beat_numbers(beats)
    slope, offset = np.polyfit(n, beats, 1)
    error_ms = float(np.median(np.abs(beats - (offset + slope * n))) * 1000)
    steady = error_ms <= STEADY_MAX_MS

    if steady:
        grid_n = np.arange(n[-1] + 1)
        grid = offset + slope * grid_n
    else:
        grid_n, grid = n, beats

    # Bar phase: the position (0-3) inside a bar that most tracked downbeats agree on.
    # One wrong downbeat in an intro can't shift the whole grid this way.
    nearest = np.abs(grid[None, :] - downbeats[:, None]).argmin(axis=1) if len(downbeats) else []
    votes = np.bincount(grid_n[nearest] % BEATS_PER_BAR, minlength=BEATS_PER_BAR)
    phase = int(votes.argmax())
    agreement = float(votes[phase] / votes.sum()) if votes.sum() else 0.0

    bars = grid[grid_n % BEATS_PER_BAR == phase]
    return Grid(
        bpm=float(60 / slope),
        offset_s=float(offset),
        steady=bool(steady),
        error_ms=error_ms,
        beats=grid,
        bar_phase=phase,
        bars=bars,
        phrases=bars[::BARS_PER_PHRASE],
        downbeat_agreement=agreement,
    )
