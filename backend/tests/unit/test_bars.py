import numpy as np
import pytest

from downbeat.analysis.bars import COLUMNS, FLOOR_DB, bar_edges, has_vocals, measure_bars

SR = 44100
BARS = np.arange(0, 8, 2.0)


def tone(freq, seconds=8.0, level=0.5):
    wave = level * np.sin(2 * np.pi * freq * np.arange(int(seconds * SR)) / SR)
    return np.stack([wave, wave], axis=1).astype(np.float32)


def stems(vocals=None, drums=None):
    silence = np.zeros((8 * SR, 2), np.float32)
    return {
        "vocals": silence if vocals is None else vocals,
        "drums": silence if drums is None else drums,
    }


@pytest.mark.parametrize(("freq", "band"), [(100, "low"), (1000, "mid"), (8000, "high")])
def test_a_tone_shows_up_in_its_own_band(freq, band):
    levels = measure_bars(tone(freq), stems(), SR, BARS, lufs=-14.0)
    assert levels.shape == (len(BARS), len(COLUMNS))
    last_bar = dict(zip(COLUMNS, levels[-1], strict=True))
    assert last_bar[band] == pytest.approx(-9, abs=0.2)  # a sine at 0.5 has an RMS of -9 dB
    others = [last_bar[b] for b in ("low", "mid", "high") if b != band]
    assert max(others) < last_bar[band] - 25


def test_volume_does_not_matter():
    loud, quiet = tone(1000, level=0.5), tone(1000, level=0.25)
    a = measure_bars(loud, stems(vocals=loud), SR, BARS, lufs=-8.0)
    b = measure_bars(quiet, stems(vocals=quiet), SR, BARS, lufs=-8.0 - 20 * np.log10(2))
    assert a[:, [1, 3]] == pytest.approx(b[:, [1, 3]], abs=0.01)


def test_vocals_are_found_in_the_right_bars():
    vocals = tone(440, level=0.1)
    vocals[: 4 * SR] = 0  # the singer starts in the third bar
    levels = measure_bars(tone(100), stems(vocals=vocals), SR, BARS, lufs=-14.0)
    assert has_vocals(levels).tolist() == [False, False, True, True]


def test_silence_gives_the_lowest_level():
    levels = measure_bars(np.zeros((8 * SR, 2), np.float32), stems(), SR, BARS, lufs=None)
    assert (levels == FLOOR_DB).all()


def test_last_bar_ends_with_a_typical_bar_or_the_track():
    assert bar_edges(BARS, 20.0)[-1] == 8.0
    assert bar_edges(BARS, 7.0)[-1] == 7.0
