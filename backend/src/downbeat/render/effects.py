"""The sound processing of the mixer: EQ, filter, echo, tempo change and limiter.

Audio has shape (n, 2). Positions of knobs and faders have one value per sample, so every
move is smooth.
"""

from collections.abc import Iterable, Iterator

import numpy as np
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import butter, istft, sosfiltfilt, stft

from downbeat.analysis.bars import HIGH_HZ, LOW_HZ

FILTER_START_HZ, FILTER_END_HZ = 20, 2000
FILTER_WINDOW = 2048  # samples, 46 ms

ECHO_FEEDBACK = 0.6  # each repeat has 60 % of the level of the one before
ECHO_REPEATS = 8

LIMIT = 0.89  # -1 dB, because MP3 encoding can add a little on top
LIMITER_S = 0.1


def gain(position: np.ndarray) -> np.ndarray:
    """Fader or knob position (0-1) to gain.

    On this curve two positions that add up to 1 give gains whose squares add up to 1. So
    when one track fades out while the other fades in, the total power stays the same.
    """
    return np.sin(position * np.pi / 2)


def eq(audio: np.ndarray, sr: int, low, mid, high) -> np.ndarray:
    """Split into three bands, change the gain of each and add them up again.

    sosfiltfilt runs each filter forwards and backwards, so nothing is delayed and the bands
    add up to exactly the input. Twice a 2nd-order Butterworth is a Linkwitz-Riley filter.
    """
    lows = sosfiltfilt(butter(2, LOW_HZ, "lowpass", fs=sr, output="sos"), audio, axis=0)
    highs = sosfiltfilt(butter(2, HIGH_HZ, "highpass", fs=sr, output="sos"), audio, axis=0)
    mids = audio - lows - highs
    return lows * gain(low)[:, None] + mids * gain(mid)[:, None] + highs * gain(high)[:, None]


def high_pass(audio: np.ndarray, sr: int, position: np.ndarray) -> np.ndarray:
    """The CFX filter knob turned right: removes more and more from the bottom up.

    The cutoff moves all the time, so we cut the audio into short overlapping windows, look
    at the spectrum of each and turn down what is below the cutoff at that moment.
    """
    if not position.any():
        return audio
    freqs, times, spectrum = stft(audio, sr, nperseg=FILTER_WINDOW, axis=0)  # (freq, 2, time)
    knob = np.interp(times, np.arange(len(audio)) / sr, position)
    cutoff = FILTER_START_HZ * (FILTER_END_HZ / FILTER_START_HZ) ** knob
    # Response of a 2nd-order Butterworth high-pass.
    ratio = (freqs[:, None] / cutoff) ** 2
    keep = np.where(knob > 0, ratio / np.sqrt(1 + ratio**2), 1.0)
    filtered = istft(spectrum * keep[:, None, :], sr, nperseg=FILTER_WINDOW, freq_axis=0)[1]
    return filtered.T[: len(audio)]


def echo_tail(beat: np.ndarray, sr: int) -> np.ndarray:
    """One beat of audio repeated, quieter every time."""
    edge = min(int(0.005 * sr), len(beat) // 2)  # 5 ms fades, so the repeats don't click
    fade = np.interp(np.arange(len(beat)), [0, edge, len(beat) - edge, len(beat)], [0, 1, 1, 0])
    repeats = [beat * fade[:, None] * ECHO_FEEDBACK**n for n in range(1, ECHO_REPEATS + 1)]
    return np.concatenate(repeats)


def change_tempo(audio: np.ndarray, sr: int, rate: float) -> np.ndarray:
    """Play faster (rate > 1) or slower without changing the pitch (Signalsmith Stretch)."""
    from python_stretch.Signalsmith import Stretch

    stretch = Stretch(0)  # fixed seed: the same input always gives the same output
    stretch.preset(2, sr)
    stretch.setTimeFactor(rate)
    return stretch.process(np.ascontiguousarray(audio.T, dtype=np.float32)).T


def limit(audio: np.ndarray, sr: int) -> np.ndarray:
    """Turn down the moments that are too loud, so the output never clips.

    `needed` is the gain each sample needs. We take the lowest within 50 ms on both sides,
    then average that over the same window, so the gain moves smoothly and is already low
    enough when the peak comes.
    """
    peak = np.abs(audio).max(axis=1)
    needed = np.minimum(1.0, LIMIT / np.maximum(peak, 1e-9))
    window = int(LIMITER_S * sr) | 1  # odd, so it is centred
    smooth = uniform_filter1d(minimum_filter1d(needed, window), window)
    return audio * np.minimum(smooth, 1.0)[:, None]


def limit_pieces(pieces: Iterable[np.ndarray], sr: int) -> Iterator[np.ndarray]:
    """The same as limit(), for audio that comes in pieces and is too long for memory.

    The gain of a sample depends on half a window on both sides, twice (lowest, then average).
    So we limit a block with one window of audio around it, and leave that part out.
    """
    around = int(LIMITER_S * sr) | 1
    block = np.zeros((0, 2))
    done = 0  # samples at the start of the block that were already given out
    for piece in pieces:
        block = np.concatenate([block, piece])
        ready = len(block) - around
        if ready - done < sr:  # wait until there is at least a second to do
            continue
        yield limit(block, sr)[done:ready]
        first = max(ready - around, 0)
        block, done = block[first:], ready - first
    yield limit(block, sr)[done:]
