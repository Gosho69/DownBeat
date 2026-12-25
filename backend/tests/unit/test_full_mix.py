"""The full mix of a set, on clicks, tones and noise."""

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from downbeat.analysis.audio import SR, Audio, AudioError, decode, stream_mp3
from downbeat.mixing import MixError
from downbeat.mixing.plan import MixPlan
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.render import full_mix as module
from downbeat.render.effects import limit, limit_pieces
from downbeat.render.full_mix import full_mix, join, write_full_mix
from downbeat.render.transition import mix_decks, render_transition

SONG = (("verse", 40),)  # 80 s at 120 BPM


def plan_for(technique, exit_bar=28, entry_bar=4, length=0, rate=1.0, ratio=1, lead=0, **changes):
    ramps = TECHNIQUES[technique].ramps((length or lead) * 4)
    fields = dict(
        a="", b="", technique=technique, exit_bar=exit_bar, entry_bar=entry_bar,
        length_bars=length, b_rate=rate, b_beats_per_beat=ratio, ramps=ramps, score=1.0,
        scored_by="b0", reasons=[], difficulty="", tutorial=[], lead_bars=lead,
        lead_beats=lead * 4.0,
    )  # fmt: skip
    return MixPlan(**(fields | changes))


def noise(track, seed=0):
    samples = np.random.default_rng(seed).normal(0, 0.1, (round(track.duration_s * SR), 2))
    return samples.astype(np.float32)


def clicks(track):
    samples = np.zeros((round(track.duration_s * SR), 2), np.float32)
    click = 0.8 * np.sin(2 * np.pi * 4000 * np.arange(441) / SR) * np.linspace(1, 0, 441)
    for beat in np.arange(0, track.duration_s - 0.1, 60 / track.bpm):
        i = round(beat * SR)
        samples[i : i + 441] += click[:, None]
    return samples


@pytest.fixture
def songs(monkeypatch):
    """Songs by file name, so the tests need no audio files."""
    songs = {}
    monkeypatch.setattr(module, "decode", lambda file: Audio(songs[file], SR))
    return songs


def render(tracks, plans):
    starts = []
    return np.concatenate(list(full_mix(tracks, plans, starts))), starts


def test_songs_are_untouched_between_the_transitions(track, songs):
    loudness = {"a": -14, "b": -11, "c": -17}
    tracks = [track(song=SONG, file=name, lufs=lufs) for name, lufs in loudness.items()]
    songs.update({t.file: noise(t, seed) for seed, t in enumerate(tracks)})
    # The echo and the filter reach to the edges of the window.
    plans = [plan_for("filter_drop", lead=4), plan_for("echo_out", lead=2)]
    mix, _ = render(tracks, plans)

    bar = 2 * SR
    gains = [1, 10 ** (-3 / 20), 10 ** (3 / 20)]
    # A until 4 bars before its exit, then B from its bar 8, then C from its bar 8. A window is
    # 8 bars long. Two samples before and after each edge must fit the song too.
    a = songs["a"] * gains[0]
    assert np.allclose(mix[SR : 24 * bar], a[SR : 24 * bar], atol=1e-7)
    assert np.allclose(mix[24 * bar : 24 * bar + 2], a[24 * bar : 24 * bar + 2], atol=1e-3)
    b = songs["b"] * gains[1]
    assert np.allclose(mix[32 * bar - 2 : 32 * bar], b[8 * bar - 2 : 8 * bar], atol=1e-3)
    assert np.allclose(mix[32 * bar : 48 * bar], b[8 * bar : 24 * bar], atol=1e-7)
    c = songs["c"] * gains[2]
    assert np.allclose(mix[56 * bar - 2 : 56 * bar], c[8 * bar - 2 : 8 * bar], atol=1e-3)
    assert np.allclose(mix[56 * bar : -SR], c[8 * bar : -SR], atol=1e-7)
    assert len(mix) == 88 * bar


def test_the_mix_starts_and_ends_without_a_click(track, songs):
    a = track(song=SONG, file="a")
    songs["a"] = np.full((round(a.duration_s * SR), 2), 0.5, np.float32)
    mix, starts = render([a], [])
    assert starts == [0]
    assert np.abs(np.diff(mix[:, 0], prepend=0, append=0)).max() < 0.01
    assert np.allclose(mix[SR:-SR], 0.5)


def test_beats_stay_on_the_grid_through_the_whole_set(track, songs):
    """Clicks on every beat: none is lost or doubled, and the tempo never jumps."""
    pytest.importorskip("python_stretch")
    bpms = [120.0, 112.0, 58.0, 90.0]
    tracks = [track(bpm, song=SONG, file=f"{bpm}") for bpm in bpms]
    songs.update({t.file: clicks(t) for t in tracks})
    plans = [
        plan_for("bass_swap", exit_bar=20, length=16, entry_bar=0, rate=120 / 112),
        plan_for("cut", exit_bar=32, rate=112 / 116, ratio=0.5),
        plan_for("cut", beats_match=False),
    ]
    mix, _ = render(tracks, plans)

    beats, loud = [], np.flatnonzero(np.abs(mix[:, 0]) > 0.15)
    for i in loud:
        if not beats or i - beats[-1] > 0.2 * SR:
            beats.append(i)
    gaps = np.diff(beats) / SR
    # Beats until the last one of each song. In the blend both songs click together.
    n = [(20 + 16) * 4, (32 - 16) * 4, (28 - 4) * 4]
    first, second, third, fourth = np.split(gaps, np.cumsum(n))
    late = 0.006  # a join may move a beat by 5 ms
    # The fade at the very start hides the beginning of the first click.
    assert np.allclose(first[1:], 60 / 120, atol=0.001)
    assert np.all((second > 60 / 120 - late) & (second < 60 / 112 + late))
    assert np.all((third > 60 / 58 - late) & (third < 60 / 56 + late))
    assert np.allclose(second[-20:], 60 / 112, atol=0.001)  # back at its own tempo
    assert np.allclose(third[-20:], 60 / 58, atol=0.001)
    assert np.allclose(fourth, 60 / 90, atol=0.001)
    assert len(fourth) == (40 - 4) * 4 - 1


@pytest.mark.parametrize("kind", ["tone", "noise"])
def test_no_click_and_no_hole_while_the_tempo_returns(track, songs, kind):
    pytest.importorskip("python_stretch")
    a, b = track(song=SONG, file="a"), track(113.0, song=SONG, file="b")
    songs["a"] = noise(a) * 0
    if kind == "tone":
        wave = 0.3 * np.sin(2 * np.pi * 220 * np.arange(round(b.duration_s * SR)) / SR)
        songs["b"] = np.stack([wave, wave], axis=1).astype(np.float32)
    else:
        songs["b"] = noise(b)
    mix, _ = render([a, b], [plan_for("cut", rate=120 / 113)])
    after = mix[32 * 2 * SR : -SR, 0]  # from the window's last bar line on
    if kind == "tone":
        assert np.abs(np.diff(after)).max() < 1.1 * 0.3 * 2 * np.pi * 220 / SR
    n = len(after) // 882  # 20 ms
    levels = 10 * np.log10(np.square(after[: n * 882]).reshape(n, 882).mean(axis=1))
    # The level of 20 ms of noise varies by itself.
    assert levels.min() > np.median(levels) - (0.5 if kind == "tone" else 3)


def test_a_last_song_without_bars_to_return_in_still_plays_to_its_end(track, songs):
    pytest.importorskip("python_stretch")
    a, b = track(song=SONG, file="a"), track(116.0, song=(("verse", 24),), file="b")
    songs.update(a=noise(a), b=noise(b, 1))
    mix, _ = render([a, b], [plan_for("bass_swap", length=16, rate=120 / 116)])  # ends at bar 24
    assert len(mix) == pytest.approx((28 + 16 + 4) * 2 * SR, abs=0.6 * SR)


@pytest.mark.parametrize("bars", [16, 17, 18, 20])
def test_a_short_last_song_ends_without_a_click(track, songs, bars):
    """The window ends at bar 16. The audio stops 0.2 s after the last bar line begins."""
    pytest.importorskip("python_stretch")
    a, b = track(song=SONG, file="a"), track(116.0, song=(("verse", bars),), file="b")
    end = b.bars[-1] + 0.2
    wave = 0.3 * np.sin(2 * np.pi * 220 * np.arange(round(end * SR)) / SR)
    songs.update(a=noise(a) * 0, b=np.stack([wave, wave], axis=1).astype(np.float32))
    mix, _ = render([a, b], [plan_for("bass_swap", length=8, rate=120 / 116)])
    after = mix[(28 + 8 + 1) * 2 * SR :, 0]
    assert np.abs(np.diff(after, append=0)).max() < 1.1 * 0.3 * 2 * np.pi * 220 / SR
    assert np.abs(after[-SR // 20 : -SR // 50]).max() > 0.2  # sound until the end, no silence
    in_window = (12 * 4 * 60 / 116) / (120 / 116)  # 12 bars of B at A's tempo
    left = end - 16 * 4 * 60 / 116
    if left < 0:  # it stops inside the window, where it plays faster
        left /= 120 / 116
    assert len(mix) / SR == pytest.approx(28 * 2 + in_window + left, abs=0.03 * max(left, 1))


def test_a_join_moves_to_where_the_waves_agree():
    t = np.arange(SR) / SR
    before, after = (
        np.repeat(np.sin(2 * np.pi * 220 * t + phase)[:, None], 2, axis=1) for phase in (0, 2)
    )
    joined = join(before, after, SR // 2)
    assert abs(len(joined) - 1.5 * SR) <= 0.005 * SR
    assert np.abs(np.diff(joined[:, 0])).max() < 1.05 * 2 * np.pi * 220 / SR
    silent = np.zeros((SR, 2))
    assert len(join(silent, silent, SR // 2)) == 1.5 * SR


def test_a_transition_in_the_set_has_the_timing_of_its_preview(track, songs):
    pytest.importorskip("python_stretch")
    a, b = track(song=SONG, file="a"), track(116.0, song=SONG, file="b")
    songs.update(a=noise(a) / 4, b=clicks(b) / 2)  # too quiet for the limiter
    plan = plan_for("bass_swap", length=8, exit_bar=24, rate=120 / 116)
    preview = render_transition(Audio(songs["a"], SR), Audio(songs["b"], SR), a, b, plan)
    mix, _ = render([a, b], [plan])
    mix = mix[16 * 2 * SR :]  # the preview starts 8 bars before the exit bar
    alone = slice(SR, 8 * 2 * SR - SR)
    assert np.allclose(mix[alone], preview[alone], atol=1e-6)
    for beat in range(32, 80):
        i = round(beat * SR / 2)
        part = mix[i : i + 2000, 0]
        around = preview[i - 500 : i + 2500, 0]
        late = np.correlate(around, part, "valid").argmax() - 500
        assert abs(late) <= 5  # samples, 0.1 ms


def test_an_echo_longer_than_the_window_ends_softly(track):
    a, b = track(180.0, song=SONG), track(70.0, song=SONG)
    song = Audio(np.full((round(a.duration_s * SR), 2), 0.5, np.float32), SR)
    silent = Audio(np.zeros((round(b.duration_s * SR), 2), np.float32), SR)
    plan = plan_for("echo_out", beats_match=False)
    mix, zero = mix_decks(song, silent, a, b, plan, 4)
    beat = round(60 / 70 * SR)
    assert np.abs(mix[zero + 5 * beat : zero + 6 * beat]).max() > 0.02
    assert not mix[zero + 6 * beat + 1 :].any()  # the 7th repeat would be cut in the middle


def test_start_times_are_when_a_song_is_first_heard(track, songs):
    bpms = [120.0, 100.0, 120.0, 120.0]
    tracks = [track(bpm, song=SONG, file=str(i)) for i, bpm in enumerate(bpms)]
    songs.update({t.file: noise(t) for t in tracks})
    plans = [
        plan_for("cut", beats_match=False),
        plan_for("filter_drop", lead=4, beats_match=False),
        plan_for("short_blend", length=8),
    ]
    plans[1].lead_beats = 5 * 4 * 100 / 120  # 5 bars of B cover 4 bars of A
    _, starts = render(tracks, plans)
    second = 28 * 2.0
    third = second + (28 - 4 - 4) * 2.4  # 4 bars before the exit bar, in bars of song 2
    fourth = third + 4 * 2.4 + (28 - 4) * 2.0
    assert starts == pytest.approx([0, second, third, fourth], abs=0.001)


def test_the_limiter_in_pieces_is_the_same_as_on_everything():
    rng = np.random.default_rng(0)
    audio = rng.normal(0, 0.3, (6 * SR, 2)) * rng.uniform(0, 3, (6 * SR, 1))
    audio[2 * SR : 4 * SR] *= 0.2
    whole = limit(audio, SR)
    for sizes in ([6 * SR], [100, 3 * SR, 7, 2 * SR + 5], [SR // 3] * 18):
        ends = np.cumsum(sizes)
        pieces = list(limit_pieces(np.split(audio, ends[ends < len(audio)]), SR))
        assert np.allclose(np.concatenate(pieces), whole, atol=1e-9)
    short = audio[:1000]
    assert np.allclose(np.concatenate(list(limit_pieces([short], SR))), limit(short, SR))


def test_no_room_between_two_transitions(track):
    tracks = [track(song=SONG, file=name) for name in ("a", "b", "c")]
    plans = [plan_for("bass_swap", length=16, exit_bar=20, entry_bar=8), plan_for("cut")]
    with pytest.raises(MixError, match="^b: no room"):
        write_full_mix(tracks, plans, Path("never.mp3"))


def test_a_song_that_drifts_can_have_no_room_although_its_bars_fit(track):
    # Its bars are half as long as its BPM says.
    drifting = track(song=SONG, file="b", steady_tempo=False, bars=list(np.arange(40.0)))
    tracks = [track(song=SONG, file="a"), drifting, track(song=SONG, file="c")]
    plans = [plan_for("cut", entry_bar=8), plan_for("cut", exit_bar=20)]
    with pytest.raises(MixError, match="^b: no room"):
        write_full_mix(tracks, plans, Path("never.mp3"))


@pytest.mark.parametrize(
    ("changes", "file"), [({"exit_bar": 40}, "a"), ({"exit_bar": 30, "length": 16}, "a"),
                          ({"entry_bar": 40}, "b"), ({"entry_bar": 30, "length": 12}, "b")]
)  # fmt: skip
def test_plans_from_an_older_analysis_are_refused(track, changes, file):
    tracks = [track(song=SONG, file="a"), track(song=SONG, file="b")]
    message = f"^{file}: analysed again since its mixes were made$"
    with pytest.raises(MixError, match=message):
        write_full_mix(tracks, [plan_for("short_blend", **changes)], Path("never.mp3"))


def test_the_whole_way_from_files_to_an_mp3(track, tmp_path):
    song = (("verse", 24),)
    tracks = [track(song=song, file=str(tmp_path / f"{name}.wav")) for name in "ab"]
    for t in tracks:
        t.lufs = -26.0  # turned up by 12 dB, so the limiter has work
        wave = 0.5 * np.sin(2 * np.pi * 440 * np.arange(round(t.duration_s * SR)) / SR)
        sf.write(t.file, wave, SR)
    path = tmp_path / "set" / "full.mp3"
    starts, duration = write_full_mix(tracks, [plan_for("cut", exit_bar=16)], path)
    assert starts == [0, 32]
    assert duration == pytest.approx((16 + 24 - 4) * 2)
    mix = decode(path)
    assert mix.duration == pytest.approx(duration, abs=0.01)
    assert np.abs(mix.samples).max() < 1
    assert list(path.parent.iterdir()) == [path]


def test_nothing_is_left_if_a_song_is_missing_halfway(track, tmp_path):
    tracks = [track(song=SONG, file=str(tmp_path / f"{name}.wav")) for name in "ab"]
    sf.write(tracks[0].file, noise(tracks[0]), SR)
    path = tmp_path / "set" / "full.mp3"
    with pytest.raises(AudioError, match="not found"):
        write_full_mix(tracks, [plan_for("cut")], path)
    assert not list(path.parent.iterdir())


def test_a_failed_ffmpeg_keeps_the_old_file(tmp_path):
    path = tmp_path / "full.mp3"
    path.write_text("old")
    with pytest.raises((RuntimeError, BrokenPipeError)):
        stream_mp3([np.zeros((SR, 2))] * 20, SR, path, bitrate="no number")
    assert path.read_text() == "old"
    assert list(tmp_path.iterdir()) == [path]
