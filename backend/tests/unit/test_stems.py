"""Uses a tiny untrained Demucs, so it checks shapes and levels, not how well it separates."""

import subprocess
import sys

import numpy as np
import pytest

pytest.importorskip("demucs")

from downbeat.analysis import stems  # noqa: E402

SR = 44100


@pytest.fixture
def small_model(monkeypatch):
    from demucs.apply import apply_model
    from demucs.htdemucs import HTDemucs

    names = ["drums", "bass", "other", "vocals"]
    model = HTDemucs(names, channels=8, bottom_channels=32, t_layers=1, segment=2).eval()
    monkeypatch.setattr(stems, "_demucs", lambda device: (model, apply_model))


def test_four_stems_as_long_as_the_track(small_model):
    noise = np.random.default_rng(0).normal(0, 0.1, (5 * SR + 123, 2)).astype(np.float32)
    first = stems.separate(noise, SR)
    assert set(first) == {"drums", "bass", "other", "vocals"}
    assert all(stem.shape == noise.shape for stem in first.values())
    again = stems.separate(noise, SR)
    assert all(np.array_equal(first[name], again[name]) for name in first)


def test_other_sample_rates_are_refused(small_model):
    with pytest.raises(ValueError, match="44100"):
        stems.separate(np.zeros((1000, 2), np.float32), 22050)


def test_the_second_track_works_after_the_section_model_loaded():
    """all-in-one-infer imports demucs_infer, which replaces the "demucs" package in memory.

    Runs in a new Python process, because the replacement stays for the whole process.
    """
    code = """
import numpy as np
import demucs.pretrained
from demucs.apply import BagOfModels
from demucs.htdemucs import HTDemucs
from downbeat.analysis.stems import separate

names = ["drums", "bass", "other", "vocals"]
small = HTDemucs(names, channels=8, bottom_channels=32, t_layers=1, segment=2)
demucs.pretrained.get_model = lambda name: BagOfModels([small]).eval()
noise = np.random.default_rng(0).normal(0, 0.1, (3 * 44100, 2)).astype(np.float32)
first = separate(noise, 44100)
import demucs_infer
second = separate(noise, 44100)
assert all(np.array_equal(first[n], second[n]) for n in names)
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
