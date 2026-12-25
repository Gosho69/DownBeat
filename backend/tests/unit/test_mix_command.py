"""`downbeat mix a.wav b.wav`, with analyses saved by an earlier run."""

import numpy as np
import pytest
import soundfile as sf

from downbeat.analysis import save
from downbeat.cli import main, saved_analysis, settings

SR = 44100


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(settings, "use_mixscorer", False)  # whatever .env says

    def run(*args):
        monkeypatch.setattr("sys.argv", ["downbeat", "mix", *map(str, args)])
        main()

    return run


def saved_track(track, tmp_path, name, bars):
    path = tmp_path / f"{name}.wav"
    analysis = track(bpm=160.0, song=[("verse", bars)], file=str(path))
    t = np.arange(int(analysis.duration_s * SR)) / SR
    sf.write(path, 0.2 * np.sin(2 * np.pi * 220 * t), SR)
    save(analysis, tmp_path / "data" / "analysis" / "jamendo" / f"{name}.json")
    return path


def test_mix_uses_saved_analyses(track, tmp_path, run, capsys):
    a, b = (saved_track(track, tmp_path, name, 24) for name in "ab")
    run(a, b)
    assert len(list((tmp_path / "data" / "mixes" / "a-b").glob("*.mp3"))) == 5
    out = capsys.readouterr().out
    assert "Analysing" not in out
    assert "Short blend" in out
    assert "Good match." in out


def test_mix_passes_the_device_to_mixscorer(track, tmp_path, run, monkeypatch):
    devices = []
    monkeypatch.setattr(
        "downbeat.cli.pick_by_sound", lambda a, b, plans, device: devices.append(device) or plans
    )
    a, b = (saved_track(track, tmp_path, name, 24) for name in "ab")
    run(a, b, "--device", "cpu")
    assert devices == ["cpu"]


def test_a_saved_analysis_is_found_for_a_name_with_brackets(track, tmp_path, run):
    path = saved_track(track, tmp_path, "Song [Extended Mix]", 24)
    assert saved_analysis(path).file == str(path)


def test_mix_says_why_it_failed(track, tmp_path, run):
    a, b = saved_track(track, tmp_path, "a", 24), saved_track(track, tmp_path, "b", 10)
    with pytest.raises(SystemExit, match="too short to mix: it has 10 bars and needs 24"):
        run(a, b)
