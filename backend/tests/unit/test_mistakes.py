"""The mistakes for the training clips: each breaks one thing, and only where it can be heard."""

import random

import pytest
from mistakes import (
    MISTAKES,
    Mix,
    b_beat,
    bars_with_two_singers,
    has_room,
    heard_sections,
    is_clean,
    on_phrase,
    transposed,
)

from downbeat.analysis.key import camelot_distance
from downbeat.mixing.candidates import KEY_CLASH
from downbeat.mixing.plan import Candidate
from downbeat.mixing.structure import phrase_starts
from downbeat.mixing.tempo import match_tempo

BLEND = Candidate("bass_swap", 64, 0, 16)
SHORT = Candidate("filter_sweep", 64, 8, 8)
CUT = Candidate("cut", 64, 16, 0)


def mix(a, b, c):
    return Mix(a, b, match_tempo(a, b), c)


def tries(kind, m, n=30):
    return [MISTAKES[kind](m, random.Random(i)) for i in range(n)]


@pytest.mark.parametrize("b_bpm", [120, 122, 60, 240])
def test_a_phrase_mistake_never_lands_on_a_phrase(track, b_bpm):
    m = mix(track(), track(b_bpm), CUT)
    assert is_clean(m) and on_phrase(m)
    for broken in tries("phrase", m):
        if broken is None:  # at half time the next section can be too far away to hear
            assert b_bpm == 60
            continue
        moved = Mix(m.a, m.b, m.tempo, broken.c)
        assert broken.c.entry_bar not in phrase_starts(m.b)
        assert has_room(moved) and is_clean(moved) and not on_phrase(moved)
        assert (broken.shift_beats, broken.speed, broken.key_shift) == (0, 1, 0)


def test_no_phrase_mistake_without_a_section_start_to_hear(track):
    m = mix(track(), track(song=(("chorus", 96),)), CUT)
    assert heard_sections(m) == [] or heard_sections(m) == [0]
    assert set(tries("phrase", m)) == {None}


@pytest.mark.parametrize("off", [-2, 0, 2])
def test_no_phrase_mistake_where_the_levels_show_another_section_start(track, off):
    levels = track().bar_levels
    b = track(bar_levels=levels[:1] * (16 + off) + levels[16:17] * (80 - off))
    assert any(tries("phrase", mix(track(), b, CUT))) == (off == 0)


def test_no_phrase_mistake_that_starts_a_section_on_the_bass_swap(track):
    m = mix(track(), track(), Candidate("short_blend", 64, 12, 4))
    assert heard_sections(m) == [4]  # 2 bars earlier is the middle of the blend
    assert set(tries("phrase", m)) == {None}


@pytest.mark.parametrize("b_bpm", [120, 60, 240])
def test_shifted_beats_never_meet_again(track, b_bpm):
    m = mix(track(), track(b_bpm), SHORT)
    # In seconds, against the shorter of the two beats.
    faster = 60 / max(m.a.bpm, b_bpm)
    for broken in tries("beats", m):
        off = broken.shift_beats * b_beat(m) / faster % 1
        assert 0.24 <= off <= 0.76


def test_b_never_starts_before_its_audio(track):
    m = mix(track(), track(), BLEND)
    assert all(broken.shift_beats > 0 for broken in tries("beats", m))


def test_a_cut_is_moved_off_the_one(track):
    m = mix(track(), track(), CUT)
    assert {abs(broken.shift_beats) for broken in tries("downbeat", m)} == {0.5, 1.0, 1.5}


def test_wrong_tempo_drifts_a_beat_and_goes_towards_the_own_speed(track):
    m = mix(track(120), track(118), SHORT)  # B has to play faster
    for broken in tries("tempo", m):
        assert broken.speed < 1 and abs(broken.speed - 1) * 32 >= 1


@pytest.mark.parametrize("key", ["8A", "9A", "7A", "8B"])
def test_a_semitone_always_clashes_with_a_matching_key(track, key):
    m = mix(track(), track(camelot=key), SHORT)
    for broken in tries("key", m):
        assert camelot_distance("8A", transposed(key, broken.key_shift)) >= KEY_CLASH


def test_transposed_is_the_real_key():
    assert transposed("8A", 1) == "3A"  # A minor to Bb minor
    assert transposed("8B", -1) == "1B"  # C major to B major


def test_no_key_mistake_when_the_keys_clash_or_are_uncertain(track):
    assert set(tries("key", mix(track(), track(camelot="1A"), SHORT))) == {None}
    assert set(tries("key", mix(track(), track(key_confidence=0.2), SHORT))) == {None}


def test_two_singers_only_where_both_sing_and_never_in_electronic_music(track):
    pop = track(genre="pop", vocals=range(32, 96)), track(genre="pop", vocals=range(8, 96))
    m = mix(*pop, Candidate("filter_sweep", 64, 0, 8))
    assert bars_with_two_singers(m) == 0
    broken = MISTAKES["vocals"](m, random.Random(0))
    moved = Mix(m.a, m.b, m.tempo, broken.c)
    assert bars_with_two_singers(moved) >= 2
    assert broken.c.entry_bar in phrase_starts(m.b) and broken.c.exit_bar in phrase_starts(m.a)

    edm = track(vocals=range(32, 96)), track(vocals=range(8, 96))
    assert MISTAKES["vocals"](mix(*edm, m.c), random.Random(0)) is None
    silent = mix(track(genre="pop"), track(genre="pop"), m.c)
    assert MISTAKES["vocals"](silent, random.Random(0)) is None


def test_two_basses_need_a_long_blend_and_a_bass(track):
    assert MISTAKES["bass"](mix(track(), track(), BLEND), None)
    assert MISTAKES["bass"](mix(track(), track(), SHORT), None) is None
    thin = track(bar_levels=[[-45.0, -20.0, -20.0, -90.0, -20.0]] * 96)
    assert MISTAKES["bass"](mix(track(), thin, BLEND), None) is None


def test_blends_and_switches_get_their_own_mistakes(track):
    switch, blend = mix(track(), track(), CUT), mix(track(), track(), BLEND)
    rng = random.Random(0)
    assert {k for k, f in MISTAKES.items() if f(switch, rng)} == {"phrase", "downbeat"}
    assert {k for k, f in MISTAKES.items() if f(blend, rng)} >= {"beats", "tempo", "key", "bass"}


def test_no_beat_mistakes_without_drums(track):
    quiet = track(bar_levels=[[-20.0, -20.0, -20.0, -90.0, -60.0]] * 96)
    for kind, c in (("beats", SHORT), ("tempo", SHORT), ("downbeat", CUT)):
        assert MISTAKES[kind](mix(track(), quiet, c), random.Random(0)) is None
