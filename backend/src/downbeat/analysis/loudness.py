"""Integrated loudness (LUFS, ITU-R BS.1770 via pyloudnorm) and sample peak."""

from dataclasses import dataclass

import numpy as np


@dataclass
class Loudness:
    lufs: float | None  # None for digital silence
    peak_db: float | None


def measure_loudness(samples: np.ndarray, sr: int) -> Loudness:
    import pyloudnorm

    lufs = pyloudnorm.Meter(sr).integrated_loudness(samples)
    peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
    return Loudness(
        lufs=float(lufs) if np.isfinite(lufs) else None,
        peak_db=float(20 * np.log10(peak)) if peak > 0 else None,
    )
