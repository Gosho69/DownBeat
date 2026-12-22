"""Tempo policy, mix points, rule score and variants."""

from itertools import product

import pytest

from downbeat.mixing import MixError, build_variants
from downbeat.mixing.candidates import entry_bars, exit_bars, find_candidates
from downbeat.mixing.plan import START, Candidate
from downbeat.mixing.rules import TERMS, WEIGHTS, score_candidate
from downbeat.mixing.structure import phrase_starts, section_at
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import match_tempo


def reason(a, b, candidate, term):
    _, reasons = score_candidate(a, b, candidate, match_tempo(a, b))
    return next(r for r in reasons if r.term == term)


def test_close_tempos_are_matched(track):
    tempo = match_tempo(track(128), track(126))
    assert tempo.matched
    assert tempo.rate == pytest.approx(128 / 126)
    assert tempo.b_beats_per_beat == 1


def test_half_and_double_time(track):
    double = match_tempo(track(64), track(126))
    assert (double.rate, double.b_beats_per_beat) == (pytest.approx(128 / 126), 2)
    half = match_tempo(track(128), track(64))
    assert (half.rate, half.b_beats_per_beat) == (pytest.approx(1), 0.5)


def test_the_stretch_limit_depends_on_the_genre_of_b(track):
    assert match_tempo(track(107), track(100, genre="edm")).matched
    hiphop = match_tempo(track(107), track(100, genre="hiphop"))
    assert (hiphop.matched, hiphop.rate) == (False, 1)
    assert "107 and 100 BPM" in hiphop.problem


def test_uncertain_beats_are_never_matched(track):
    assert not match_tempo(track(steady_tempo=False), track()).matched
    assert not match_tempo(track(), track(downbeat_agreement=0.5)).matched


def test_phrases_restart_at_a_section_that_is_off_the_count(track):
    assert phrase_starts(track(song=[("intro", 4), ("verse", 16)])) == [0, 4, 12]
    # One bar off is an error of the section model, so the count goes on.
    assert phrase_starts(track(song=[("intro", 9), ("verse", 15)])) == [0, 8, 16]
    late = track(song=[("intro", 9), ("verse", 15)])
    assert section_at(late, 8) == "verse"


def test_mix_points_are_late_in_a_and_early_in_b(track):
    assert exit_bars(track()) == [64, 72, 80, 88]
    assert entry_bars(track()) == [0, 8, 16, 24, 32]


def test_without_matched_beats_the_tracks_never_overlap(track):
    a, b = track(100), track(128)
    found = {c.technique for c in find_candidates(a, b, match_tempo(a, b))}
    assert found == {"cut", "echo_out", "filter_drop"}


def test_no_short_blend_over_two_singers(track):
    singing = track(vocals=range(96))
    for a, b, allowed in [(singing, singing, False), (singing, track(), True)]:
        found = {c.technique for c in find_candidates(a, b, match_tempo(a, b))}
        assert ("short_blend" in found) == allowed
        assert "bass_swap" in found


def test_weights_add_up_to_one():
    assert sum(WEIGHTS.values()) == pytest.approx(1)
    assert WEIGHTS.keys() == TERMS.keys()


def test_score_and_reasons_of_a_perfect_mix(track):
    blend = Candidate("bass_swap", 80, 0, 16)
    score, reasons = score_candidate(track(), track(), blend, match_tempo(track(), track()))
    assert score == pytest.approx(1)
    assert [r.text for r in reasons] == [
        "Both tracks are in the same key (8A).",
        "B keeps its own speed.",
        "The intro of B comes in over the outro of A.",
        "The vocals never overlap.",
        "The energy stays about the same.",
        "Bass swap is a usual choice for electronic music.",
    ]


def test_each_term_drops_for_its_own_problem(track):
    a, blend, cut = track(), Candidate("bass_swap", 80, 0, 16), Candidate("cut", 80, 0, 0)
    assert reason(a, track(camelot="2B"), blend, "key").score == 0
    assert reason(a, track(camelot="2B"), cut, "key").score == 0.5
    assert reason(a, track(120 / 1.04), blend, "tempo").score == pytest.approx(0.75)
    assert reason(a, a, Candidate("bass_swap", 64, 32, 16), "sections").score == 0.3
    singing = track(vocals=range(2, 4)), track(vocals=range(82, 96))
    assert reason(singing[1], singing[0], blend, "vocals").score == 0.5
    assert reason(track(vocals=[79]), a, cut, "vocals").score == 0.6
    assert reason(a, track(level=-26.0), blend, "energy").score == 0.5
    assert "6 dB quieter" in reason(a, track(level=-26.0), blend, "energy").text
    assert reason(a, track(genre="pop"), blend, "style").score == 0.4


def test_missing_sections_give_a_neutral_score(track):
    a = track(sections=[])
    assert reason(a, a, Candidate("bass_swap", 80, 0, 16), "sections").score == 0.5


TRACKS = {
    "edm": {},
    "near": {"bpm": 124.0, "camelot": "9A"},
    "drifting": {"steady_tempo": False, "genre": "latin"},
    "slow, singing": {"bpm": 62.0, "camelot": "3B", "genre": "rnb", "vocals": range(96)},
    "hip-hop": {"bpm": 90.0, "genre": "hiphop", "song": [("intro", 4), ("verse", 40)]},
    "no genre or sections": {"genre": None, "sections": []},
    "shortest": {"song": [("verse", 24)]},
}


@pytest.mark.parametrize(("x", "y"), list(product(TRACKS, TRACKS)))
def test_any_pair_gives_five_different_mixes(track, x, y):
    plans = build_variants(track(**TRACKS[x]), track(**TRACKS[y]))
    assert len(plans) == 5
    assert len({p.technique for p in plans}) >= 3
    assert len({(p.exit_bar, p.entry_bar) for p in plans}) >= 2
    assert len({(p.technique, p.exit_bar, p.entry_bar) for p in plans}) == 5
    scores = [p.score for p in plans]
    assert scores == sorted(scores, reverse=True)
    assert all(0 <= s <= 1 for s in scores)
    assert all(p.tutorial and len(p.reasons) == len(TERMS) for p in plans)


def test_tracks_that_are_too_short_are_refused(track):
    with pytest.raises(MixError, match="only 16 bars"):
        build_variants(track(song=[("verse", 16)]), track())


@pytest.mark.parametrize("name", TECHNIQUES)
def test_every_technique_ends_with_a_out_and_b_unchanged(name):
    for length in TECHNIQUES[name].lengths:
        ramps = TECHNIQUES[name].ramps(length * 4)
        end = {(r.deck, r.control): r.to_value for r in ramps}
        assert end["A", "volume"] == 0
        assert all(end.get(("B", control), value) == value for control, value in START.items())
        assert max(r.end for r in ramps) == length * 4
