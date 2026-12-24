import numpy as np
import pytest

from downbeat.mixing.fit import GOOD_FIT, match_problems, song_fit


def levels(drums=-20.0, high=-20.0):
    return [[-20.0, -20.0, high, -90.0, drums]] * 96


def test_the_same_song_fits_perfectly(track):
    a = track(timbre=[20.0] * 14)
    fit = song_fit(a, a)
    assert (fit.score, fit.problems) == (pytest.approx(1), [])


def test_half_and_double_tempo_feel_alike(track):
    assert song_fit(track(64), track(128)).parts["pace"] == 1
    assert song_fit(track(120), track(80)).parts["pace"] < 0.2


def test_each_difference_is_named(track):
    a = track()
    assert song_fit(a, track(camelot="8B")).problems == ["one is in major and the other in minor"]
    assert song_fit(a, track(bar_levels=levels(drums=-60))).problems == ["B has weaker drums"]
    assert song_fit(a, track(bar_levels=levels(high=-50))).problems == ["B sounds darker"]
    x, y = track(timbre=[20.0] * 14), track(timbre=[26.0] * 14)
    assert song_fit(x, y).problems == ["the sound is different"]


def test_songs_that_differ_in_everything_are_a_bad_fit(track):
    b = track(80, camelot="8B", bar_levels=levels(drums=-60, high=-50))
    assert song_fit(track(120), b).score < 0.2 < GOOD_FIT


def test_a_good_match_needs_beats_and_keys_that_match(track):
    assert match_problems(track(), track(camelot="9A")) == []
    assert match_problems(track(), track(camelot="10A")) == [
        "the keys 8A and 10A are too far apart"
    ]
    assert match_problems(track(120), track(100, genre="hiphop")) == [
        "120 and 100 BPM are too far apart"
    ]


def test_a_good_match_needs_a_fit_and_a_steady_beat(track):
    assert match_problems(track(), track(124)) == []
    # One difference alone is fine.
    assert match_problems(track(), track(camelot="8B")) == []
    drifting = track(steady_tempo=False)
    assert match_problems(track(), drifting) == ["the tempo of one track drifts"]
    far = track(80, camelot="8B", bar_levels=levels(drums=-60))
    assert "the pace is different" in match_problems(track(), far)


def test_timbre_tells_a_tone_from_noise():
    pytest.importorskip("librosa")
    from downbeat.analysis.timbre import measure_timbre

    sr = 44100
    tone = np.sin(2 * np.pi * 440 * np.arange(2 * sr) / sr)
    noise = np.random.default_rng(0).normal(0, 0.3, 2 * sr)
    assert measure_timbre(tone, sr).shape == (14,)
    assert measure_timbre(tone, sr)[:7].mean() > measure_timbre(noise, sr)[:7].mean() + 3
