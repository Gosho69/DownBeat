import subprocess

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


def test_rejects_too_big(tmp_path, monkeypatch):
    path = tmp_path / "sine.wav"
    write_sine(path)
    monkeypatch.setattr(audio_module, "MAX_BYTES", 1000)
    with pytest.raises(AudioError, match="larger than"):
        decode(path)


def test_length_limit_does_not_trust_the_file_header(tmp_path, monkeypatch):
    path = tmp_path / "sine.flac"
    write_sine(path)
    data = bytearray(path.read_bytes())
    # FLAC keeps the total number of samples in the low 36 bits of bytes 18-25. Say 1 s.
    data[21] &= 0xF0
    data[22:26] = (22050).to_bytes(4, "big")
    path.write_bytes(data)
    assert sf.info(path).duration == pytest.approx(1.0)
    monkeypatch.setattr(audio_module, "MAX_SECONDS", 3)
    with pytest.raises(AudioError, match="longer than"):
        decode(path)


def test_length_limit_does_not_trust_the_timestamps(tmp_path, monkeypatch):
    write_sine(tmp_path / "sine.wav", seconds=60)
    path = tmp_path / "zero.mkv"
    # Every packet says that it starts at 0:00, so ffmpeg never reaches the -t limit.
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", tmp_path / "sine.wav", "-bsf:a", "setts=ts=0", path],
        check=True,
    )
    sizes = []
    run = subprocess.run

    def measured(*args, **kwargs):
        result = run(*args, **kwargs)
        sizes.append(len(result.stdout))
        return result

    monkeypatch.setattr(audio_module.subprocess, "run", measured)
    monkeypatch.setattr(audio_module, "MAX_SECONDS", 3)
    with pytest.raises(AudioError, match="longer than"):
        decode(path)
    assert sizes[0] < 5 * SR * 8  # not the whole minute


def test_ctrl_c_does_not_reach_ffmpeg(tmp_path, monkeypatch):
    """Or a worker that is stopped would mark the song as "not an audio file"."""
    alone = []
    run = subprocess.run

    def noted(*args, **kwargs):
        alone.append(kwargs.get("start_new_session"))
        return run(*args, **kwargs)

    monkeypatch.setattr(audio_module.subprocess, "run", noted)
    audio_module.write_mp3(np.zeros((SR, 2)), SR, tmp_path / "a.mp3")
    decode(tmp_path / "a.mp3")
    assert alone == [True, True]


def test_rejects_playlists_that_point_to_other_files(tmp_path):
    write_sine(tmp_path / "someone_else.wav")
    path = tmp_path / "upload.mp3"
    path.write_text("ffconcat version 1.0\nfile someone_else.wav\nduration 5\n")
    with pytest.raises(AudioError, match="not an audio file"):
        decode(path)


@pytest.mark.parametrize("name", ["-dash.wav", "AC:DC.wav", "Жарава ♭.wav"])
def test_any_file_name_works(tmp_path, monkeypatch, name):
    write_sine(tmp_path / name)
    monkeypatch.chdir(tmp_path)
    assert decode(name).duration == pytest.approx(5.0, abs=0.01)


def test_decoding_keeps_the_level(tmp_path):
    path = tmp_path / "stereo.wav"
    wave = 0.5 * np.sin(2 * np.pi * 440 * np.arange(SR) / SR)
    sf.write(path, np.stack([wave, wave], axis=1), SR)
    assert np.abs(decode(path).samples).max() == pytest.approx(0.5, abs=0.001)


@pytest.mark.parametrize("bad", [np.nan, np.inf, 3e38])
def test_rejects_samples_that_are_not_numbers(tmp_path, bad):
    path = tmp_path / "damaged.wav"
    samples = np.zeros(SR, dtype=np.float32)
    samples[100] = bad
    sf.write(path, samples, SR, subtype="FLOAT")
    with pytest.raises(AudioError, match="damaged"):
        decode(path)
