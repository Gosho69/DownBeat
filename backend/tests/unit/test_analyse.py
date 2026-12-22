"""End-to-end analysis on a generated drum loop."""

import numpy as np
import pytest
import soundfile as sf

pytest.importorskip("essentia")
pytest.importorskip("pyloudnorm")

import downbeat.analysis as analysis  # noqa: E402
from downbeat.analysis.bars import has_vocals  # noqa: E402
from downbeat.analysis.beats import Beats  # noqa: E402
from downbeat.cli import main  # noqa: E402

SR = 44100
BPM = 124.0


def drum_loop(path, seconds=40.0):
    """Kick on every beat, hi-hat between beats, and an A minor chord pad underneath."""
    t = np.arange(int(seconds * SR)) / SR
    pad = sum(np.sin(2 * np.pi * f * t) for f in (220.0, 261.63, 329.63)) * 0.1
    out = pad.copy()
    beat = 60 / BPM
    kick_t = np.arange(int(0.15 * SR)) / SR
    kick = np.sin(2 * np.pi * 55 * kick_t) * np.exp(-kick_t * 30) * 0.8
    hat_t = np.arange(int(0.03 * SR)) / SR
    hat = np.random.default_rng(0).normal(0, 0.1, len(hat_t)) * np.exp(-hat_t * 150)
    for start in np.arange(0, seconds - 0.2, beat):
        i = int(start * SR)
        out[i : i + len(kick)] += kick
        j = int((start + beat / 2) * SR)
        out[j : j + len(hat)] += hat
    sf.write(path, np.stack([out, out], axis=1), SR)


def fake_beats(mono, sr, genre_group=None, device="cpu"):
    assert genre_group == "edm"
    beats = np.arange(0, len(mono) / sr - 0.2, 60 / BPM)
    return Beats(beats=beats, downbeats=beats[::4], octave_fix="none")


def fake_stems(samples, sr, device="cpu"):
    """Everything is drums, and nobody sings."""
    silence = np.zeros_like(samples)
    return {"drums": samples, "bass": silence, "other": silence, "vocals": silence}


def fake_segments(stems, sr, device="cpu"):
    return [(0.0, 15.3, "intro"), (15.3, 40.0, "chorus")]


@pytest.fixture
def no_models(monkeypatch):
    monkeypatch.setattr(analysis, "track_beats", fake_beats)
    monkeypatch.setattr(analysis, "separate", fake_stems)
    monkeypatch.setattr("downbeat.analysis.sections.predict_segments", fake_segments)


def test_analyse_and_save_round_trip(tmp_path, no_models):
    path = tmp_path / "loop.wav"
    drum_loop(path)

    result = analysis.analyse(path, genre_group="edm", device="cpu")
    assert result.bpm == pytest.approx(BPM, abs=0.01)
    assert result.steady_tempo
    assert result.camelot == "8A"
    assert result.peak_db == pytest.approx(0, abs=1)
    assert result.lufs == pytest.approx(-12, abs=3)
    assert "bars uncertain" not in result.summary()
    assert result.bars[0] == pytest.approx(0.0, abs=0.001)
    assert [s.label for s in result.sections] == ["intro", "chorus"]
    assert result.sections[1].start_s == result.bars[8]  # 15.3 s moved to the bar at 15.48 s
    assert len(result.bar_levels) == len(result.bars)
    assert not has_vocals(result.bar_levels).any()
    assert result.preview_start_s == result.bars[5]  # the last bar that leaves 30 s

    analysis.save(result, tmp_path / "loop.json")
    assert analysis.load(tmp_path / "loop.json") == result
    assert not list(tmp_path.glob("*.tmp"))


def test_cli_skips_a_second_file_with_the_same_name(tmp_path, monkeypatch, capsys, no_models):
    files = [tmp_path / "loop.wav", tmp_path / "loop.flac"]
    for path in files:
        drum_loop(path)
    args = ["downbeat", "analyse", "--genre", "edm", "--out", str(tmp_path), *map(str, files)]
    monkeypatch.setattr("sys.argv", args)
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 1
    assert "already wrote loop.json" in capsys.readouterr().err
    assert analysis.load(tmp_path / "loop.json").file == str(files[0])


def test_beat_this_finds_the_tempo(tmp_path):
    """Runs the real Beat This! model (downloads its checkpoint the first time)."""
    try:
        import beat_this.inference  # noqa: F401

        from downbeat.analysis.beats import track_beats
    except (ImportError, RuntimeError) as e:
        pytest.skip(f"Beat This! not available: {e}")

    path = tmp_path / "loop.wav"
    drum_loop(path)
    audio = analysis.decode(path)
    found = track_beats(audio.mono, audio.sr, genre_group="edm", device="cpu")
    bpm = 60 / np.median(np.diff(found.beats))
    assert bpm == pytest.approx(BPM, abs=1)
