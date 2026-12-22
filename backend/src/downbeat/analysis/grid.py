"""Beat grid: BPM, offset, bars and phrases from the tracked beats.

Most dance music has a fixed tempo, so the beats lie on a straight line:
    time of beat n = offset + n * seconds_per_beat
numpy.polyfit finds the line that fits the tracked beats best (least squares). Its slope
gives the BPM and the grid fills any beat the tracker missed.

Pop, R&B and Latin tracks with a live drummer can drift, and some tracks jump in the middle.
If the tracked beats don't stay close to the line, the track is marked as not steady and
keeps the tracked beats and downbeats instead of the straight grid.
"""

from dataclasses import dataclass

import numpy as np

# Steady means at most 10 % of the beats are more than 70 ms from the line. A median would
# not notice a track that jumps off the line for its last third. Tuned by the week 3 ear check.
FAR_MS = 70.0
MAX_FAR_SHARE = 0.1

BEATS_PER_BAR = 4
BARS_PER_PHRASE = 8
MIN_BEATS = 16


@dataclass
class Grid:
    bpm: float
    offset_s: float  # time of the first beat
    steady: bool
    error_ms: float  # median distance of the tracked beats from the line
    beats: np.ndarray  # the beat times we use: the line if steady, else the tracked beats
    bars: np.ndarray  # bar start times
    phrases: np.ndarray  # phrase start times (every 8 bars from the first bar)
    downbeat_agreement: float  # 0..1, how well the tracked downbeats fit 4-beat bars


def typical_step(beats: np.ndarray) -> float:
    """Seconds per beat, as the mean of the normal gaps (missed and extra beats left out).

    The median alone is not enough: Beat This! rounds its times to 20 ms, so the median gap
    at 128 BPM is 460 ms instead of 468.75 ms.
    """
    gaps = np.diff(beats)
    median = np.median(gaps)
    return float(gaps[np.abs(gaps - median) < 0.2 * median].mean())


def fit_line(beats: np.ndarray) -> tuple[float, float]:
    """Seconds per beat and offset of the straight line through the beats.

    Numbering the beats 0, 1, 2, ... breaks as soon as the tracker misses or adds one.
    Instead we wrap time around a circle that is one beat long. With the right beat length
    all beats land on the same spot of the circle, so we try lengths within 2 % of the
    typical gap and keep the one where the beats are closest together. That tells us the
    number of every beat, and polyfit then gives the exact line.
    """
    steps = typical_step(beats) * np.linspace(0.98, 1.02, 2001)
    centres = np.exp(2j * np.pi * beats / steps[:, None]).mean(axis=1)
    best = np.abs(centres).argmax()
    step = steps[best]
    offset = np.angle(centres[best]) / (2 * np.pi) * step

    n = np.round((beats - offset) / step)
    near = np.abs(beats - (offset + n * step)) < 0.15 * step  # leave out false beats
    step, offset = np.polyfit(n[near], beats[near], 1)
    return float(step), float(offset)


def fit_grid(beats: np.ndarray, downbeats: np.ndarray, duration: float = np.inf) -> Grid:
    if len(beats) < MIN_BEATS:
        raise ValueError(f"only {len(beats)} beats found, need at least {MIN_BEATS}")

    step, offset = fit_line(beats)
    n = np.round((beats - offset) / step)
    distance_ms = np.abs(beats - (offset + n * step)) * 1000
    steady = np.mean(distance_ms > FAR_MS) <= MAX_FAR_SHARE

    if steady:
        start = offset + n[0] * step
        grid = start + step * np.arange(n[-1] - n[0] + 1)
        # Bars start on the position (0-3) that most tracked downbeats agree on, so one
        # wrong downbeat in an intro can't shift the whole grid.
        positions = np.round((downbeats - start) / step).astype(int) % BEATS_PER_BAR
        votes = np.bincount(positions, minlength=BEATS_PER_BAR)
        bars = grid[votes.argmax() :: BEATS_PER_BAR]
        agreement = votes.max() / max(1, len(downbeats))
    else:
        step = typical_step(beats)
        grid = beats
        bars = downbeats if len(downbeats) else beats[::BEATS_PER_BAR]
        # Share of tracked bars that really have 4 beats.
        bar_lengths = np.diff(np.searchsorted(beats, downbeats))
        agreement = np.mean(bar_lengths == BEATS_PER_BAR) if len(bar_lengths) else 0.0

    # The fitted line can put the last beat a few ms after the audio ends. A bar there would
    # be silent and could hold a section start, so it is dropped.
    grid, bars = grid[grid < duration], bars[bars < duration]

    return Grid(
        bpm=60 / step,
        offset_s=float(grid[0]),
        steady=bool(steady),
        error_ms=float(np.median(distance_ms)),
        beats=grid,
        bars=bars,
        phrases=bars[::BARS_PER_PHRASE],
        downbeat_agreement=float(agreement),
    )
