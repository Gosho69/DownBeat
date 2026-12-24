import numpy as np
import pytest

from downbeat.analysis.beats import TEMPO_RANGES, fix_octave
from downbeat.analysis.grid import fit_grid, typical_step


def click_times(bpm=128.0, beats=200, offset=0.5):
    return offset + np.arange(beats) * 60 / bpm


def as_tracked(times):
    """Round to 20 ms, like Beat This! does (it works in frames of 1/50 s)."""
    return np.round(times * 50) / 50


def tempo(beats):
    return 60 / np.median(np.diff(beats))


def test_steady_track_gives_exact_bpm_and_offset():
    beats = click_times() + np.random.default_rng(0).normal(0, 0.005, 200)  # 5 ms tracker noise
    grid = fit_grid(beats, beats[2::4])
    assert grid.bpm == pytest.approx(128.0, abs=0.05)
    assert grid.offset_s == pytest.approx(0.5, abs=0.005)
    assert grid.steady
    assert grid.bars[0] == pytest.approx(0.5 + 2 * 60 / 128, abs=0.005)
    assert np.array_equal(grid.phrases, grid.bars[::8])


@pytest.mark.parametrize("bpm", [72, 90, 110, 124, 126, 128, 130, 140, 146])
def test_beat_times_rounded_to_frames_still_give_the_exact_bpm(bpm):
    true = click_times(bpm=bpm, beats=int(3.5 * bpm))  # a 3.5 minute track
    beats = as_tracked(true)
    grid = fit_grid(beats, beats[::4])
    assert grid.steady
    assert grid.bpm == pytest.approx(bpm, abs=0.05)
    assert grid.beats == pytest.approx(true, abs=0.011)


def test_typical_step_is_not_rounded_to_frames():
    assert typical_step(as_tracked(click_times(bpm=128))) == pytest.approx(60 / 128, abs=0.0005)


def test_missed_beats_are_filled_in():
    beats = np.delete(as_tracked(click_times()), [50, 51, 52])  # a breakdown the tracker missed
    grid = fit_grid(beats, beats[::4])
    assert grid.bpm == pytest.approx(128.0, abs=0.05)
    assert len(grid.beats) == 200


def test_extra_beats_do_not_shift_the_grid():
    true = click_times()
    extra = (true[[30, 70, 110]] + true[[31, 71, 111]]) / 2  # three false half-beats
    grid = fit_grid(np.sort(np.concatenate([as_tracked(true), extra])), true[::4])
    assert grid.steady
    assert grid.beats == pytest.approx(true, abs=0.011)
    assert grid.bars == pytest.approx(true[::4], abs=0.011)


def test_early_beats_before_a_gap_do_not_change_the_tempo():
    true = click_times(beats=300)
    beats = as_tracked(true)
    early = np.arange(20, 300, 25)
    beats[early] -= 0.18 * 60 / 128  # tracked early, and the beat after it is missed
    grid = fit_grid(np.delete(beats, early + 1), true[::4])
    assert grid.bpm == pytest.approx(128.0, abs=0.05)
    assert grid.beats == pytest.approx(true, abs=0.011)


def test_drifting_tempo_is_flagged_and_keeps_tracked_beats_and_bars():
    beats = np.cumsum(np.linspace(0.5, 0.56, 200))  # 120 BPM slowing to about 107
    grid = fit_grid(beats, beats[2::4])
    assert not grid.steady
    assert grid.bpm == pytest.approx(113.2, abs=0.5)
    assert np.array_equal(grid.beats, beats)
    assert np.array_equal(grid.bars, beats[2::4])
    assert grid.downbeat_agreement == 1.0


def test_jump_in_the_middle_is_not_steady():
    beats = click_times(beats=300)
    beats[240:] += 0.5 * 60 / 128  # an edit moves the last fifth by half a beat
    assert not fit_grid(beats, beats[::4]).steady


@pytest.mark.parametrize(("jitter_ms", "steady"), [(15, True), (60, False)])
def test_steady_depends_on_the_distance_from_the_line(jitter_ms, steady):
    noise = np.random.default_rng(0).normal(0, jitter_ms / 1000, 200)
    beats = click_times(bpm=100) + noise
    assert fit_grid(beats, beats[::4]).steady is steady


def test_one_wrong_downbeat_does_not_move_the_bars():
    beats = click_times()
    grid = fit_grid(beats, np.concatenate([[beats[1]], beats[4::4]]))
    assert grid.bars[0] == pytest.approx(beats[0], abs=0.001)
    assert 0.9 < grid.downbeat_agreement < 1


def test_three_four_time_has_low_downbeat_agreement():
    beats = click_times()
    assert fit_grid(beats, beats[::3]).downbeat_agreement < 0.5


def test_no_downbeats_means_no_agreement():
    beats = click_times()
    grid = fit_grid(beats, np.array([]))
    assert grid.downbeat_agreement == 0
    assert len(grid.bars) == 50


def test_no_beat_or_bar_starts_after_the_track_ends():
    beats = click_times(beats=197)  # the last beat is also the start of bar 50
    duration = beats[-1] - 0.01  # the fitted line can land a few ms after the audio ends
    grid = fit_grid(beats, beats[::4], duration)
    assert grid.beats.max() < duration
    assert grid.bars.max() < duration
    assert len(grid.bars) == 49


def test_too_few_beats_is_an_error():
    with pytest.raises(ValueError):
        fit_grid(click_times(beats=8), click_times(beats=2))


def test_half_time_is_doubled():
    beats = click_times(bpm=64)
    fixed = fix_octave(beats, beats[::4], (110, 150))
    assert fixed.octave_fix == "doubled"
    assert tempo(fixed.beats) == pytest.approx(128)
    assert len(fixed.downbeats) == 2 * len(beats[::4]) - 1


def test_double_time_is_halved_keeping_the_downbeat():
    beats = click_times(bpm=180)
    fixed = fix_octave(beats, beats[1::4], (70, 115))
    assert fixed.octave_fix == "halved"
    assert tempo(fixed.beats) == pytest.approx(90)
    assert fixed.beats[0] == beats[1]
    assert np.array_equal(fixed.downbeats, beats[1::8])


def test_halving_stays_on_the_beat_after_a_missed_beat():
    beats = click_times(bpm=180, beats=400)
    fixed = fix_octave(np.delete(beats, 151), beats[::4], (70, 115))
    assert np.array_equal(fixed.beats, beats[::2])


def test_tempo_in_range_is_left_alone():
    beats = click_times()
    assert fix_octave(beats, beats[::4], (110, 150)).octave_fix == "none"


@pytest.mark.parametrize(
    ("tracked", "expected"),
    [(130, 130), (80, 80), (160, 80), (56, 112)],  # 130: "Dance Till Day", really 130 BPM
)
def test_rnb_range(tracked, expected):
    beats = click_times(bpm=tracked)
    fixed = fix_octave(beats, beats[::4], TEMPO_RANGES["rnb"])
    assert tempo(fixed.beats) == pytest.approx(expected)


def test_halving_keeps_the_bars_after_a_missed_downbeat():
    beats = click_times(bpm=180)
    fixed = fix_octave(beats, np.delete(beats[::4], 1), (70, 115))
    assert np.array_equal(fixed.downbeats, beats[::8])


def test_doubling_puts_every_downbeat_on_a_beat():
    gaps = 60 / 64 + np.random.default_rng(1).uniform(-0.04, 0.04, 199)  # a loose drummer
    beats = np.concatenate([[0.5], 0.5 + np.cumsum(gaps)])
    fixed = fix_octave(beats, beats[::4], (110, 150))
    assert fixed.octave_fix == "doubled"
    assert np.isin(fixed.downbeats, fixed.beats).all()


def test_double_time_without_downbeats_is_halved():
    beats = np.arange(0, 60, 60 / 170)
    fixed = fix_octave(beats, np.array([]), (70, 115))
    assert fixed.octave_fix == "halved"
    assert len(fixed.downbeats) == 0
    assert np.diff(fixed.beats) == pytest.approx(120 / 170)
