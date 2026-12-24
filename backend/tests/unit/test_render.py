"""The renderer, on clicks, tones and noise."""

import json

import numpy as np
import pytest
import soundfile as sf
from scipy.signal import lfilter

from downbeat.analysis.audio import Audio, decode
from downbeat.mixing import build_variants
from downbeat.mixing.plan import MixPlan
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.render import effects
from downbeat.render.files import write_variants
from downbeat.render.transition import positions, render_transition

SR = 44100


def stereo(wave):
    return np.stack([wave, wave], axis=1).astype(np.float32)


def tone(freq, seconds=1.0, amplitude=0.5):
    return stereo(amplitude * np.sin(2 * np.pi * freq * np.arange(int(seconds * SR)) / SR))


def rms(audio):
    return np.sqrt(np.mean(audio**2))


def silence(analysis):
    return np.zeros((int(analysis.duration_s * SR), 2), np.float32)


def plan_for(technique, length, exit_bar=80, entry_bar=8, rate=1.0, ratio=1, lead=0):
    ramps = TECHNIQUES[technique].ramps((length or lead) * 4)
    return MixPlan("a", "b", technique, exit_bar, entry_bar, length, rate, ratio, ramps,
                   1.0, "b0", [], "", [], lead, lead * 4.0)  # fmt: skip


def test_eq_changes_nothing_with_all_knobs_in_the_middle():
    noise = stereo(np.random.default_rng(0).normal(0, 0.2, SR))
    on = np.ones(SR)
    assert np.allclose(effects.eq(noise, SR, on, on, on), noise, atol=1e-6)


@pytest.mark.parametrize(("freq", "band"), [(50, 0), (800, 1), (9000, 2)])
def test_each_eq_knob_removes_its_own_band(freq, band):
    knobs = [np.ones(SR) for _ in range(3)]
    knobs[band] = np.zeros(SR)
    audio = tone(freq)
    assert rms(effects.eq(audio, SR, *knobs)) < 0.15 * rms(audio)
    knobs = [1 - k for k in knobs]  # only this band on
    assert rms(effects.eq(audio, SR, *knobs)) > 0.85 * rms(audio)


def test_high_pass_removes_the_bass_and_keeps_the_highs():
    full = np.ones(SR)
    assert rms(effects.high_pass(tone(100), SR, full)) < 0.01
    assert rms(effects.high_pass(tone(9000), SR, full)) == pytest.approx(rms(tone(9000)), rel=0.05)
    half_way = np.repeat([0.0, 1.0], [SR // 2, SR - SR // 2])
    out = effects.high_pass(tone(100), SR, half_way)
    assert np.allclose(out[:15000], tone(100)[:15000], atol=1e-3)
    assert rms(out[-15000:-3000]) < 0.01


def test_echo_gets_quieter_with_every_repeat():
    beat = tone(440, 0.5)
    tail = effects.echo_tail(beat, SR).reshape(effects.ECHO_REPEATS, len(beat), 2)
    levels = [rms(repeat) for repeat in tail]
    assert levels[0] == pytest.approx(0.6 * rms(beat), rel=0.02)
    assert levels[1] / levels[0] == pytest.approx(0.6)
    assert levels[-1] < 0.02 * rms(beat)


def test_limiter_never_clips_and_leaves_quiet_audio_alone():
    loud = tone(60, amplitude=3.0)
    assert np.abs(effects.limit(loud, SR)).max() <= effects.LIMIT + 1e-9
    quiet = tone(60, amplitude=0.5)
    assert np.allclose(effects.limit(quiet, SR), quiet)


def test_low_end_never_doubles_or_disappears():
    """In every blend the two basslines together keep between about half and full power."""
    for name, technique in TECHNIQUES.items():
        for length in technique.lengths if technique.overlaps else ():
            beats = np.linspace(-4, length * 4 + 4, 5000)
            power = 0
            for deck in "AB":
                ramps = [r for r in technique.ramps(length * 4) if r.deck == deck]
                low = effects.gain(positions(ramps, "low", beats, 0.02))
                power = power + (low * effects.gain(positions(ramps, "volume", beats, 0.02))) ** 2
            assert power.max() <= 1.001, name
            assert power.min() >= 0.45, name


@pytest.mark.parametrize(("bpm_b", "ratio"), [(120.0, 1), (116.0, 1), (62.0, 0.5), (124.0, 1)])
def test_beats_of_both_tracks_land_together(track, bpm_b, ratio):
    """Clicks on every beat of B must land on the beats of A, up to the end of the mix."""
    pytest.importorskip("python_stretch")
    a, b = track(120.0), track(bpm_b)
    clicks = silence(b)
    click = tone(4000, 0.01, 0.8) * np.linspace(1, 0, 441)[:, None]
    for beat in np.arange(0, b.duration_s - 0.1, 60 / bpm_b):
        i = round(beat * SR)
        clicks[i : i + len(click)] += click
    plan = plan_for("bass_swap", 16, rate=120.0 * ratio / bpm_b, ratio=ratio)
    out = render_transition(Audio(silence(a), SR), Audio(clicks, SR), a, b, plan)[:, 0]

    zero = 32 * SR // 2  # 8 bars of A come first
    step = SR / 2 / ratio  # samples between B's beats in the mix
    assert len(out) == zero + 24 * 4 * SR // 2
    for n in range(int(40 * ratio), int(80 * ratio)):  # B's fader is up from beat 32
        expected = zero + round(n * step)
        window = out[expected - 2000 : expected + 2000]
        found = np.correlate(window, click[:, 0], "valid").argmax() - 2000
        assert abs(found) <= 0.001 * SR


def test_a_plays_unchanged_before_the_mix_and_is_gone_after_it(track):
    a, b = track(), track()
    noise = np.random.default_rng(0).normal(0, 0.1, (int(a.duration_s * SR), 1))
    song = np.repeat(noise, 2, axis=1).astype(np.float32)
    clip = render_transition(Audio(song, SR), Audio(silence(b), SR), a, b, plan_for("cut", 0))
    zero = 16 * SR
    start = round(a.bars[80] * SR) - zero
    middle = slice(SR, zero - SR)
    assert np.allclose(clip[middle], song[start + SR : start + zero - SR], atol=1e-6)
    assert not clip[zero + 1 :].any()


def test_echo_rings_on_after_the_fader_is_down(track):
    a, b = track(), track()
    song = tone(1000, a.duration_s, 0.1)
    clip = render_transition(Audio(song, SR), Audio(silence(b), SR), a, b, plan_for("echo_out", 0))
    zero, beat = 16 * SR, SR // 2
    assert rms(clip[zero : zero + beat]) == pytest.approx(0.6 * rms(song), rel=0.05)
    assert not clip[zero + 8 * beat + 1 :].any()


@pytest.mark.parametrize("technique", ["echo_out", "filter_drop"])
def test_no_hole_before_the_switch(track, technique):
    """With B faded in, no beat around the switch is much quieter than the song before it."""
    a, b = track(), track()
    rng = np.random.default_rng(0)
    # Songs have most of their power in the bass, so mix brown-ish and white noise.
    white = rng.normal(0, 0.1, (int(a.duration_s * SR), 2))
    song = (lfilter([0.1], [1, -0.98], white, axis=0) + 0.3 * white).astype(np.float32)
    beat = SR // 2
    drops = {}
    for lead in (0, 4):
        clip = render_transition(
            Audio(song, SR), Audio(song[::-1].copy(), SR), a, b, plan_for(technique, 0, lead=lead)
        )
        levels = [20 * np.log10(rms(clip[i : i + beat])) for i in range(SR, 24 * SR, beat)]
        drops[lead] = levels[0] - min(levels)
    assert drops[4] < drops[0] - 1
    assert drops[4] < 8


@pytest.mark.parametrize("bpm_b", [120.0, 90.0])
def test_entry_bar_lands_on_the_switch_after_a_lead(track, bpm_b):
    a, b = track(120.0), track(bpm_b)
    song = silence(b)
    entry = round(b.bars[8] * SR)
    song[entry : entry + 441] = tone(4000, 0.01, 0.8)
    plan = plan_for("echo_out", 0, lead=4)
    plan.lead_beats = 16 * 120 / bpm_b
    out = render_transition(Audio(silence(a), SR), Audio(song, SR), a, b, plan)[:, 0]
    assert abs(np.flatnonzero(np.abs(out) > 0.05)[0] - 16 * SR) <= 0.002 * SR


def test_loud_tracks_never_clip(track):
    a = track(lufs=-20.0)  # turned up by 6 dB
    noise = np.random.default_rng(0).uniform(-1, 1, (int(a.duration_s * SR), 2))
    audio = Audio(noise.astype(np.float32), SR)
    for name, technique in TECHNIQUES.items():
        clip = render_transition(audio, audio, a, a, plan_for(name, technique.lengths[0]))
        assert np.abs(clip).max() <= effects.LIMIT + 1e-9, name


def test_write_variants(tmp_path, track):
    song = tmp_path / "song.wav"
    a = track(bpm=160.0, song=[("intro", 8), ("chorus", 16)], file=str(song))
    sf.write(song, tone(440, a.duration_s, 0.2), SR)
    plans = build_variants(a, a)
    folder = tmp_path / "mixes"
    folder.mkdir()
    (folder / "1-old.mp3").touch()
    paths = write_variants(a, a, plans, folder)
    assert [p.name for p in paths] == [f"{i}-{p.technique}.mp3" for i, p in enumerate(plans, 1)]
    assert not (folder / "1-old.mp3").exists()
    assert decode(paths[0]).duration > 15
    assert "1. Load track A" in paths[0].with_suffix(".txt").read_text()
    saved = json.loads((folder / "plans.json").read_text())
    assert [p["score"] for p in saved] == [p.score for p in plans]
