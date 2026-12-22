"""Uses a tiny untrained Demucs, so it checks shapes and levels, not how well it separates."""

import numpy as np
import pytest

pytest.importorskip("demucs")

from downbeat.analysis import stems  # noqa: E402

SR = 44100


@pytest.fixture
def small_model(monkeypatch):
    from demucs.htdemucs import HTDemucs

    names = ["drums", "bass", "other", "vocals"]
    model = HTDemucs(names, channels=8, bottom_channels=32, t_layers=1, segment=2).eval()
    monkeypatch.setattr(stems, "_model", lambda device: model)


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
