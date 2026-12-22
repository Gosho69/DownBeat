import numpy as np
import pytest

pytest.importorskip("pyloudnorm")

from downbeat.analysis.loudness import measure_loudness  # noqa: E402

SR = 44100


def sine(amplitude):
    t = np.arange(10 * SR) / SR
    wave = amplitude * np.sin(2 * np.pi * 997 * t)
    return np.stack([wave, wave], axis=1)


def test_full_scale_sine_is_about_zero_lufs():
    # ITU-R BS.1770: a 997 Hz sine at 0 dBFS in both channels reads about 0 LUFS.
    assert measure_loudness(sine(1.0), SR).lufs == pytest.approx(0.0, abs=0.5)


def test_half_amplitude_is_6_db_quieter():
    loud, quiet = measure_loudness(sine(1.0), SR), measure_loudness(sine(0.5), SR)
    assert loud.lufs - quiet.lufs == pytest.approx(6.02, abs=0.1)
    assert quiet.peak_db == pytest.approx(-6.02, abs=0.01)


def test_silence_has_no_loudness():
    result = measure_loudness(np.zeros((SR * 5, 2)), SR)
    assert result.lufs is None
    assert result.peak_db is None
