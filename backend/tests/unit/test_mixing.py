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
    # One bar off, and nothing after it agrees: an error of the section model.
    assert phrase_starts(track(song=[("intro", 9), ("verse", 15)])) == [0, 8, 16]
    assert phrase_starts(track(song=[("intro", 7), ("verse", 9), ("chorus", 8)])) == [0, 8, 16]
    late = track(song=[("intro", 9), ("verse", 15)])
    assert section_at(late, 8) == "verse"


def test_one_bar_off_counts_when_the_next_section_confirms_it(track):
    # The song really has one extra bar at the start.
    late = track(song=[("intro", 9), ("verse", 8), ("chorus", 8)])
    assert phrase_starts(late) == [0, 9, 17]
    # A 7 bar bridge: the last chorus starts at 23, not at 24.
    short = track(song=[("verse", 16), ("bridge", 7), ("chorus", 8), ("chorus", 8)])
    assert phrase_starts(short) == [0, 8, 16, 23, 31]


def test_mix_points_are_section_starts_late_in_a_and_early_in_b(track):
    assert exit_bars(track()) == [64, 80]
    assert entry_bars(track()) == [0, 16]


def test_mix_points_are_phrase_starts_when_there_are_too_few_sections(track):
    assert exit_bars(track(sections=[])) == [64, 72, 80, 88]
    assert entry_bars(track(sections=[])) == [0, 8, 16, 24, 32]


def test_blends_can_end_where_a_section_of_b_starts(track):
    a, b = track(), track(song=[("intro", 10), ("verse", 38), ("chorus", 48)])
    found = find_candidates(a, b, match_tempo(a, b))
    assert 2 in {c.entry_bar for c in found if c.length_bars == 8}  # skips two bars of intro
    assert 2 not in {c.entry_bar for c in found if not c.length_bars}
    good, off = Candidate("filter_sweep", 80, 2, 8), Candidate("filter_sweep", 80, 0, 8)
    assert reason(a, b, good, "sections").score > reason(a, b, off, "sections").score
    assert "verse of B starts" in reason(a, b, good, "sections").text


def test_half_time_blends_count_the_bars_of_b(track):
    a, b = track(64), track(128, song=[("intro", 16), ("verse", 40), ("chorus", 40)])
    found = find_candidates(a, b, match_tempo(a, b))
    # 4 bars of A last 8 bars of B.
    assert 8 in {c.entry_bar for c in found if c.length_bars == 4}


def test_without_matched_beats_there_are_no_blends(track):
    a, b = track(100), track(128)
    found = {c.technique for c in find_candidates(a, b, match_tempo(a, b))}
    assert found == {"cut", "echo_out", "filter_drop"}


def test_b_is_faded_in_only_where_it_has_enough_bars(track):
    a, b = track(100), track(120)
    found = find_candidates(a, b, match_tempo(a, b))
    assert {c.lead_bars for c in found if c.entry_bar == 0} == {0}
    assert {c.lead_bars for c in found if c.technique == "echo_out"} == {0, 2, 4}
    assert {c.lead_bars for c in found if c.technique == "cut"} == {0}


def test_b_is_never_faded_in_while_it_sings(track):
    a, b = track(100), track(120, vocals=range(10, 16), sections=[])
    leads = {(c.entry_bar, c.lead_bars) for c in find_candidates(a, b, match_tempo(a, b))}
    assert {lead for entry, lead in leads if entry == 16} == {0}
    assert {lead for entry, lead in leads if entry == 8} == {0, 2, 4}


def test_without_matched_beats_the_beginning_of_b_comes_first(track):
    plans = build_variants(track(100), track(120, vocals=range(1, 96)))
    assert plans[0].entry_bar == 0
    assert sum(p.entry_bar == 0 for p in plans) <= 3


def test_blends_come_first_when_the_beats_match(track):
    a = track(vocals=range(96))
    assert build_variants(a, track())[0].length_bars > 0


def test_b_starting_inside_a_sung_line_scores_low(track):
    b = track(vocals=range(10, 20))
    assert reason(track(), b, Candidate("cut", 80, 16, 0), "vocals").score == 0.3
    assert reason(track(), b, Candidate("cut", 80, 8, 0), "vocals").score == 1


def test_no_switch_into_a_quiet_start(track):
    levels = [[-40.0, -40.0, -40.0, -90.0, -40.0]] * 8 + [[-20.0, -20.0, -20.0, -90.0, -20.0]] * 88
    b = track(bar_levels=levels)
    found = find_candidates(track(), b, match_tempo(track(), b))
    assert 0 not in {c.entry_bar for c in found if not c.length_bars}
    assert 0 in {c.entry_bar for c in found if c.length_bars}


def test_a_filter_on_a_song_that_is_only_bass_leaves_a_hole(track):
    a = track(bar_levels=[[-10.0, -40.0, -40.0, -90.0, -20.0]] * 96)
    b = track(level=-15.0)
    drop, cut = Candidate("filter_drop", 80, 8, 0), Candidate("cut", 80, 8, 0)
    assert reason(a, b, drop, "energy").score == 0
    assert reason(a, b, cut, "energy").score > 0.5
    assert reason(a, b, Candidate("filter_drop", 80, 8, 0, 4), "energy").score > 0.5


def test_no_switch_after_a_has_gone_quiet(track):
    levels = [[-20.0, -20.0, -20.0, -90.0, -20.0]] * 84 + [[-40.0, -40.0, -40.0, -90.0, -90.0]] * 12
    a = track(bar_levels=levels)
    found = find_candidates(a, track(100), match_tempo(a, track(100)))
    assert {c.exit_bar for c in found} == {64, 80}


def test_clashing_keys_only_play_together_for_a_short_time(track):
    a, b = track(), track(camelot="2B")
    assert max(c.length_bars for c in find_candidates(a, b, match_tempo(a, b))) == 8


def test_matching_beats_give_at_least_two_blends(track):
    for genre in ("edm", "hiphop"):
        a = track(genre=genre, vocals=range(96))
        assert sum(p.length_bars > 0 for p in build_variants(a, a)) >= 2


def test_the_lead_covers_its_bars_at_any_tempo(track):
    plans = build_variants(track(100), track(128, camelot="2B"))
    faded = [p for p in plans if p.lead_bars]
    assert faded
    for p in faded:
        assert p.lead_beats == pytest.approx(p.lead_bars * 4 * 100 / 128, abs=0.001)
        assert p.lead_beats >= -min(r.start for r in p.ramps if r.deck == "B")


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
        "The songs are close in energy and mood.",
        "Both tracks are in the same key (8A).",
        "B keeps its own speed.",
        "The intro of B comes in over the outro of A, and A is gone when the chorus of B starts.",
        "The vocals never overlap.",
        "The energy stays about the same.",
        "B builds up over 16 bars while A still plays.",
        "Bass swap is a usual choice for electronic music.",
    ]


def test_the_fit_reason_says_what_is_different(track):
    blend = Candidate("bass_swap", 80, 0, 16)
    bright = {"bar_levels": [[-20.0, -20.0, -10.0, -90.0, -20.0]] * 96}
    text = reason(track(), track(145, camelot="8B"), blend, "fit").text
    assert text == (
        "The songs are close in energy and mood, but the pace is different and one is in major"
        " and the other in minor."
    )
    text = reason(track(), track(145, camelot="8B", **bright), blend, "fit").text
    assert text.startswith("The songs are far apart in energy and mood: the pace is different ")


def test_each_term_drops_for_its_own_problem(track):
    a, blend, cut = track(), Candidate("bass_swap", 80, 0, 16), Candidate("cut", 80, 0, 0)
    assert reason(a, track(camelot="2B"), blend, "key").score == 0
    assert reason(a, track(camelot="2B"), cut, "key").score == 0.5
    assert reason(a, track(120 / 1.04), blend, "tempo").score == pytest.approx(0.75)
    assert reason(a, a, Candidate("bass_swap", 64, 32, 16), "sections").score == 0.7
    singing = track(vocals=range(2, 4)), track(vocals=range(82, 96))
    assert reason(singing[1], singing[0], blend, "vocals").score == 0.5
    assert reason(track(vocals=[79]), a, cut, "vocals").score == 0.6
    assert reason(a, track(level=-26.0), blend, "energy").score == 0.5
    assert "6 dB quieter" in reason(a, track(level=-26.0), blend, "energy").text
    assert reason(a, track(genre="pop"), blend, "style").score == 0.8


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
    with pytest.raises(MixError, match="it has 16 bars"):
        build_variants(track(song=[("verse", 16)]), track())


@pytest.mark.parametrize("name", TECHNIQUES)
def test_every_technique_ends_with_a_out_and_b_unchanged(name):
    technique = TECHNIQUES[name]
    for length, lead in product(technique.lengths, technique.leads):
        ramps = technique.ramps((length or lead) * 4)
        end = {(r.deck, r.control): r.to_value for r in ramps}
        assert end["A", "volume"] == 0
        assert all(end.get(("B", control), value) == value for control, value in START.items())
        assert max(r.end for r in ramps) == length * 4


def loudness(*parts):
    """Bar levels from (bars, dB) parts, without vocals."""
    return [[db, db, db, -90.0, db] for bars, db in parts for _ in range(bars)]


def test_a_hole_inside_a_blend_is_heard_by_the_energy_term(track):
    blend = Candidate("bass_swap", 80, 0, 16)
    silent_start = track(bar_levels=loudness((16, -60.0), (80, -20.0)))
    assert reason(track(), silent_start, blend, "energy").score < 0.3
    assert "quieter during the mix" in reason(track(), silent_start, blend, "energy").text
    fading = track(bar_levels=loudness((80, -20.0), (4, -20.0), (12, -50.0)))
    assert reason(fading, silent_start, blend, "energy").score == 0


def test_one_serious_flaw_spoils_a_mix(track):
    blend = Candidate("bass_swap", 80, 0, 16)
    clean, _ = score_candidate(track(), track(), blend, match_tempo(track(), track()))
    a, b = track(vocals=range(96)), track(vocals=range(96))
    singing, _ = score_candidate(a, b, blend, match_tempo(a, b))
    assert singing < clean * 0.7


def test_a_blend_that_misses_the_section_by_one_bar_scores_less(track):
    b = track(song=[("intro", 9), ("verse", 16), ("chorus", 71)])
    exact, early = Candidate("filter_sweep", 80, 1, 8), Candidate("filter_sweep", 80, 0, 8)
    assert reason(track(), b, exact, "sections").score > reason(track(), b, early, "sections").score


def test_an_early_start_in_b_is_never_inside_a_sung_line(track):
    song = [("intro", 10), ("verse", 38), ("chorus", 48)]
    a, singing = track(), track(song=song, vocals=range(0, 10))
    entries = {c.entry_bar for c in find_candidates(a, singing, match_tempo(a, singing))}
    assert 2 not in entries


def test_a_blend_uses_phrases_when_the_last_sections_are_too_short_for_it(track):
    a = track(song=[("verse", 90), ("bridge", 4), ("outro", 2)])
    exits = {c.exit_bar for c in find_candidates(a, track(), match_tempo(a, track()))
             if c.length_bars == 16}  # fmt: skip
    assert exits == {64, 72, 80}


def test_vocals_in_every_second_bar_of_a_double_time_song_are_found(track):
    a, b = track(64, vocals=range(96)), track(128, vocals=range(1, 96, 2))
    c = Candidate("short_blend", 64, 0, 4)
    assert reason(a, b, c, "vocals").score == 0


def test_b_should_be_past_its_intro_when_a_is_gone(track):
    b = track(song=[("intro", 8), ("intro", 8), ("verse", 80)])
    into_intro, into_verse = Candidate("bass_swap", 80, 0, 8), Candidate("bass_swap", 80, 8, 8)
    assert reason(track(), b, into_intro, "sections").score == pytest.approx(0.6)
    assert reason(track(), b, into_verse, "sections").score == 1
    assert "still in its intro" in reason(track(), b, into_intro, "sections").text
    switch_intro, switch_verse = Candidate("cut", 80, 8, 0), Candidate("cut", 80, 16, 0)
    intro, verse = (reason(track(), b, c, "sections").score for c in (switch_intro, switch_verse))
    assert intro < verse - 0.1


def with_levels(track, song, low=(), drums=(), **changes):
    """A track at -20 dB, with other levels in some bars: (first bar, end bar, dB)."""
    levels = [[-20.0, -20.0, -20.0, -90.0, -20.0] for _ in range(sum(n for _, n in song))]
    for column, parts in ((0, low), (4, drums)):
        for first, end, db in parts:
            for bar in range(first, end):
                levels[bar][column] = db
    return track(song=song, bar_levels=levels, **changes)


def test_a_blend_that_ends_where_the_bass_of_b_drops_out_loses(track):
    song = [("intro", 12), ("verse", 8), ("break", 16), ("chorus", 60)]
    b = with_levels(track, song, low=[(12, 20, -24.0), (20, 28, -45.5)])
    early, late = Candidate("filter_sweep", 80, 12, 8), Candidate("eq_blend", 80, 20, 16)
    energy = reason(track(), b, early, "energy")
    assert energy.score == 0
    assert energy.text == "B has much less bass than usual right after the mix."
    assert reason(track(), b, late, "energy").score > 0.9
    tempo = match_tempo(track(), b)
    assert (
        score_candidate(track(), b, late, tempo)[0] > score_candidate(track(), b, early, tempo)[0]
    )
    first = build_variants(track(), b)[0]
    assert first.entry_bar + first.length_bars != 20


def test_a_blend_that_ends_where_bass_and_drums_of_b_drop_out_loses(track):
    song = [("intro", 32), ("chorus", 8), ("break", 8), ("chorus", 72)]
    b = with_levels(track, song, low=[(40, 48, -35.0)], drums=[(40, 48, -65.0)])
    blend = Candidate("short_blend", 80, 32, 8)
    energy = reason(track(), b, blend, "energy")
    assert energy.score == 0
    assert energy.text == "B has much less bass and drums than usual right after the mix."
    first = build_variants(track(), b)[0]
    assert first.entry_bar + first.length_bars != 40


def test_short_breaks_and_softer_parts_keep_their_score(track):
    cut, song = Candidate("cut", 80, 16, 0), [("intro", 16), ("chorus", 80)]
    fill = with_levels(track, song, low=[(16, 19, -80.0)], drums=[(16, 19, -80.0)])
    softer = with_levels(track, song, low=[(16, 24, -29.0)], drums=[(16, 24, -29.0)])
    for b in (fill, softer):
        assert "much less" not in reason(track(), b, cut, "energy").text


def test_b_may_start_from_its_own_beginning_without_bass_or_drums(track):
    b = with_levels(track, [("intro", 16), ("verse", 80)], low=[(0, 16, -40.0)],
                    drums=[(0, 16, -55.0)], bpm=120)  # fmt: skip
    for levels in b.bar_levels[1:]:
        levels[3] = -20.0  # B sings, so every later start cuts into a line
    assert reason(track(100), b, Candidate("cut", 80, 0, 0), "energy").score > 0.8
    assert reason(track(100), b, Candidate("cut", 80, 8, 0), "energy").score < 0.3
    assert build_variants(track(100), b)[0].entry_bar == 0


@pytest.mark.parametrize("shift", [0.0, -30.0])
def test_songs_without_bass_or_drums_are_not_punished_for_it(track, shift):
    # What is left in those two columns moves by 40 dB, but nobody hears it.
    bare = []
    for bar in range(96):
        faint = -50.0 if bar // 8 % 2 else -90.0
        bare.append([faint + shift, -20.0 + shift, -20.0 + shift, -90.0, faint + shift])
    b = track(bar_levels=bare)
    plans = build_variants(track(level=-20.0 + shift), b)
    assert len(plans) == 5
    assert not any("much less" in r.text for p in plans for r in p.reasons)
    in_the_faint_part = Candidate("cut", 80, 16, 0)
    assert reason(track(level=-20.0 + shift), b, in_the_faint_part, "energy").score > 0.8
