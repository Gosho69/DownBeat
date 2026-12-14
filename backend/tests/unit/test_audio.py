import numpy as np
import pytest
import soundfile as sf

from downbeat.analysis import audio as audio_module
from downbeat.analysis.audio import SR, AudioError, decode


def write_sine(path, seconds=5.0, sr=22050):
    t = np.arange(int(seconds * sr)) / sr
    sf.write(path, 0.5 * np.sin(2 * np.pi * 440 * t), sr)


def test_decodes_to_44k_stereo(tmp_path):
    path = tmp_path / "sine.wav"
    write_sine(path)
    audio = decode(path)
    assert audio.sr == SR
    assert audio.samples.shape[1] == 2
    assert audio.duration == pytest.approx(5.0, abs=0.01)


def test_rejects_text_file(tmp_path):
    path = tmp_path / "notes.mp3"
    path.write_text("not audio")
    with pytest.raises(AudioError, match="not an audio file"):
        decode(path)


def test_rejects_too_long(tmp_path, monkeypatch):
    path = tmp_path / "sine.wav"
    write_sine(path)
    monkeypatch.setattr(audio_module, "MAX_SECONDS", 3)
    with pytest.raises(AudioError, match="longer than"):
        decode(path)


def test_rejects_missing_file(tmp_path):
    with pytest.raises(AudioError, match="not found"):
        decode(tmp_path / "nothing.mp3")
