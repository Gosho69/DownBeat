"""Five levels in dB for every bar: low, mid, high, vocals and drums.

low/mid/high split the full mix at the same frequencies as the EQ knobs in Mixxx, so "low"
is what the LOW knob controls. vocals and drums are the levels of those Demucs stems.

Everything is measured as if the track was already turned to -14 LUFS, the level the mixer
uses, so quiet and loud tracks can be compared.
"""

import numpy as np
from scipy.signal import butter, sosfilt

LOW_HZ, HIGH_HZ = 246, 2500  # Mixxx's default EQ split points
TARGET_LUFS = -14.0
FLOOR_DB = -100.0  # digital silence
VOCAL_DB = -40.0  # a bar louder than this in the vocal stem has vocals (tuned by ear)
COLUMNS = ["low", "mid", "high", "vocals", "drums"]


def bar_edges(bars: np.ndarray, duration: float) -> np.ndarray:
    """Bar starts plus the end of the last bar, which is as long as a typical bar."""
    length = np.median(np.diff(bars)) if len(bars) > 1 else duration
    return np.append(bars, min(bars[-1] + length, duration))


def level_per_bar(samples: np.ndarray, edges: np.ndarray) -> np.ndarray:
    """RMS level in dB of each bar. edges are sample positions."""
    power = np.mean(samples.astype(np.float64) ** 2, axis=1)
    means = [power[a:b].mean() if b > a else 0.0 for a, b in zip(edges, edges[1:], strict=False)]
    return 10 * np.log10(np.maximum(means, 10 ** (FLOOR_DB / 10)))


def measure_bars(
    samples: np.ndarray,
    stems: dict[str, np.ndarray],
    sr: int,
    bars: np.ndarray,
    lufs: float | None,
) -> np.ndarray:
    """One row per bar, one column per entry in COLUMNS."""
    edges = np.round(bar_edges(bars, len(samples) / sr) * sr).astype(int).clip(0, len(samples))
    filters = [  # low, mid, high
        butter(4, LOW_HZ, "lowpass", fs=sr, output="sos"),
        butter(4, [LOW_HZ, HIGH_HZ], "bandpass", fs=sr, output="sos"),
        butter(4, HIGH_HZ, "highpass", fs=sr, output="sos"),
    ]
    levels = [level_per_bar(sosfilt(sos, samples, axis=0), edges) for sos in filters]
    levels += [level_per_bar(stems[name], edges) for name in ("vocals", "drums")]

    gain = TARGET_LUFS - lufs if lufs is not None else 0.0
    return np.maximum(np.stack(levels, axis=1) + gain, FLOOR_DB)


def total_level(levels: np.ndarray) -> np.ndarray:
    """Level in dB of each bar, all frequencies together."""
    return 10 * np.log10((10 ** (np.asarray(levels)[:, :3] / 10)).sum(axis=1))


def has_vocals(levels: np.ndarray) -> np.ndarray:
    """True for every bar with vocals."""
    return np.asarray(levels)[:, COLUMNS.index("vocals")] > VOCAL_DB
