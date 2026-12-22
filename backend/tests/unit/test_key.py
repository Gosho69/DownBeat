import numpy as np
import pytest

from downbeat.analysis.key import CAMELOT, camelot_distance, to_camelot


def test_wheel_has_all_24_keys_once():
    assert len(CAMELOT) == 24
    assert len(set(CAMELOT.values())) == 24


@pytest.mark.parametrize(
    ("text", "camelot"),
    [("8A", "8A"), ("12b", "12B"), ("A minor", "8A"), ("Am", "8A"), ("F#m", "11A"),
     ("C#m", "12A"), ("Db major", "3B"), ("C", "8B"), ("G#", "4B"),
     ("F♯m", "11A"), ("G♯m/A♭m", "1A"), ("A Minor", "8A"), ("Cb", "1B")],
)  # fmt: skip
def test_to_camelot(text, camelot):
    assert to_camelot(text) == camelot


@pytest.mark.parametrize("text", ["", "H", "13A", "1m", "E#"])
def test_to_camelot_rejects_unknown_keys(text):
    with pytest.raises(ValueError, match="unknown key"):
        to_camelot(text)


@pytest.mark.parametrize(
    ("a", "b", "steps"),
    [("8A", "8A", 0), ("8A", "9A", 1), ("8A", "8B", 1), ("12A", "1A", 1), ("8A", "2A", 6),
     ("8A", "9B", 2)],
)  # fmt: skip
def test_camelot_distance(a, b, steps):
    assert camelot_distance(a, b) == steps


def test_detects_a_minor_chord():
    pytest.importorskip("essentia")
    from downbeat.analysis.key import detect_key

    sr = 44100
    t = np.arange(10 * sr) / sr
    notes = [220.0, 261.63, 329.63]  # A, C, E
    mono = sum(np.sin(2 * np.pi * f * t) for f in notes) / 3
    key = detect_key(mono, sr)
    assert key.camelot == "8A"
