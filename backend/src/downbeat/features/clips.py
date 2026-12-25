"""The sound MixScorer hears: one clip of the mix, one of song A alone and one of song B alone.

MuQ takes 24 kHz mono. Every clip has the same length and the same loudness, so the model can't
score a mix by those. Training and the app must both use these functions.
"""

import numpy as np
from scipy.signal import resample_poly

from downbeat.analysis import Analysis
from downbeat.analysis.audio import Audio
from downbeat.mixing.plan import BEATS_PER_BAR, MixPlan
from downbeat.render.transition import BARS_AROUND, cut_out

MODEL_SR = 24000
# The renderer gives 8 bars before and after a mix. 10 s is less than that up to 160 BPM, after
# its 2 s fade-out is taken off.
MIX_S = 20.0  # around the middle of the mix
SONG_S = 10.0  # the end of A before its exit, and the start of B from its entry
LEVEL = 10 ** (-23 / 20)  # RMS of every clip


def at_level(clip: np.ndarray) -> np.ndarray:
    return (clip * LEVEL / max(np.sqrt(np.mean(clip**2)), 1e-9)).astype(np.float32)


def model_clip(samples: np.ndarray, sr: int, start: int, seconds: float) -> np.ndarray:
    part = cut_out(samples, start, round(seconds * sr)).mean(axis=1)
    return at_level(resample_poly(part, MODEL_SR, sr))


def mix_clip(mix: np.ndarray, sr: int, a: Analysis, plan: MixPlan) -> np.ndarray:
    """The middle of a rendered transition. For a switch, that is the moment of the switch."""
    beat = 60 / a.bpm
    zero = min(a.bars[plan.exit_bar], BARS_AROUND * BEATS_PER_BAR * beat)
    middle = zero + plan.length_bars * BEATS_PER_BAR / 2 * beat
    return model_clip(mix, sr, round((middle - MIX_S / 2) * sr), MIX_S)


def exit_clip(audio_a: Audio, a: Analysis, exit_bar: int) -> np.ndarray:
    start = round((a.bars[exit_bar] - SONG_S) * audio_a.sr)
    return model_clip(audio_a.samples, audio_a.sr, start, SONG_S)


def entry_clip(audio_b: Audio, b: Analysis, entry_bar: int) -> np.ndarray:
    return model_clip(audio_b.samples, audio_b.sr, round(b.bars[entry_bar] * audio_b.sr), SONG_S)
