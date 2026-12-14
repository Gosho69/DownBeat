import numpy as np
import pytest

from downbeat.analysis.beats import fix_octave
from downbeat.analysis.grid import fit_grid


def click_times(bpm=128.0, beats=200, offset=0.5):
    return offset + np.arange(beats) * 60 / bpm


def test_steady_track_gives_exact_bpm_and_offset():
    beats = click_times() + np.random.default_rng(0).normal(0, 0.005, 200)  # 5 ms tracker noise
    downbeats = beats[2::4]
    grid = fit_grid(beats, downbeats)
    assert grid.bpm == pytest.approx(128.0, abs=0.05)
    assert grid.offset_s == pytest.approx(0.5, abs=0.005)
    assert grid.steady
    assert grid.bar_phase == 2
    assert grid.bars[0] == pytest.approx(0.5 + 2 * 60 / 128, abs=0.005)
    assert len(grid.phrases) == len(grid.bars[::8])


def test_missed_beats_are_filled_in():
    beats = np.delete(click_times(), [50, 51, 52])  # a breakdown the tracker missed
    grid = fit_grid(beats, beats[::4])
    assert grid.bpm == pytest.approx(128.0, abs=0.01)
    assert len(grid.beats) == 200


def test_drifting_tempo_is_flagged_and_keeps_tracked_beats():
    beats = np.cumsum(np.linspace(0.5, 0.56, 200))  # 120 BPM slowing to about 107
    grid = fit_grid(beats, beats[::4])
    assert not grid.steady
    assert np.array_equal(grid.beats, beats)


def test_one_wrong_downbeat_does_not_move_the_bars():
    beats = click_times()
    downbeats = np.concatenate([[beats[1]], beats[4::4]])
    assert fit_grid(beats, downbeats).bar_phase == 0


def test_too_few_beats_is_an_error():
    with pytest.raises(ValueError):
        fit_grid(click_times(beats=8), click_times(beats=2))


def test_half_time_is_doubled():
    beats = click_times(bpm=64)
    fixed = fix_octave(beats, beats[::4], (110, 150))
    assert fixed.octave_fix == "doubled"
    assert 60 / np.median(np.diff(fixed.beats)) == pytest.approx(128)
    assert len(fixed.downbeats) == 2 * len(beats[::4]) - 1


def test_double_time_is_halved_keeping_the_downbeat():
    beats = click_times(bpm=180)
    fixed = fix_octave(beats, beats[1::4], (70, 115))
    assert fixed.octave_fix == "halved"
    assert 60 / np.median(np.diff(fixed.beats)) == pytest.approx(90)
    assert fixed.beats[0] == beats[1]


def test_tempo_in_range_is_left_alone():
    beats = click_times()
    assert fix_octave(beats, beats[::4], (110, 150)).octave_fix == "none"
