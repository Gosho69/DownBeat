"""Choosing one variant per transition, so that all of them fit."""

from dataclasses import replace

import pytest

from downbeat.mixing.sequence import Option, best_choices, has_room

BLEND = Option(exit_bar=80, entry_bar=8, length_bars=16, b_rate=1.0, score=0.5)


def option(score, exit_bar=80, entry_bar=8):
    return Option(exit_bar, entry_bar, 0, 1.0, score)


@pytest.mark.parametrize(("exit_bar", "room"), [(36, True), (35, False)])
def test_a_song_plays_at_least_four_bars_alone(exit_bar, room):
    # The first window ends at bar 8 + 16 + 4 = 28, the second starts 4 bars before the exit.
    assert has_room(BLEND, replace(BLEND, exit_bar=exit_bar), 120, 120) == room


@pytest.mark.parametrize(
    ("bpm_a", "bpm_b", "rate", "exit_bar"),
    [
        (120, 116, 1.034483, 36),  # stretched to A's tempo: a bar of B for a bar of A
        (64, 126, 1.015873, 56),  # two bars of B for a bar of A
        (128, 64, 1.0, 26),  # half a bar of B
        (100, 125, 1.0, 41),  # not matched: B plays 1.25 bars in a bar of A
    ],
)
def test_room_is_counted_in_bars_of_the_song_in_the_middle(bpm_a, bpm_b, rate, exit_bar):
    before = replace(BLEND, b_rate=rate)
    assert has_room(before, replace(BLEND, exit_bar=exit_bar), bpm_a, bpm_b)
    assert not has_room(before, replace(BLEND, exit_bar=exit_bar - 1), bpm_a, bpm_b)


def test_the_best_score_wins_when_everything_fits():
    options = [[option(0.5), option(0.9)], [option(0.8), option(0.7)]]
    assert best_choices([120] * 3, options, [None, None]) == [1, 0]


def test_a_lower_score_is_taken_if_the_sum_is_higher():
    # The best first mix comes in so late that only a bad second mix still fits.
    first = [option(0.9, entry_bar=60), option(0.8, entry_bar=8)]
    second = [option(0.9, exit_bar=64), option(0.2, exit_bar=80)]
    assert best_choices([120] * 3, [first, second], [None, None]) == [1, 0]


def test_picks_are_respected():
    first = [option(0.9, entry_bar=60), option(0.8, entry_bar=8)]
    second = [option(0.9, exit_bar=64), option(0.2, exit_bar=80)]
    assert best_choices([120] * 3, [first, second], [0, None]) == [0, 1]
    assert best_choices([120] * 3, [first, second], [None, 1]) == [0, 1]
    assert best_choices([120] * 3, [first, second], [0, 0]) is None


def test_no_combination_fits():
    options = [[option(0.9, entry_bar=70)], [option(0.9)]]
    assert best_choices([120] * 3, options, [None, None]) is None


def test_the_lower_index_wins_a_tie():
    same = [option(0.5), option(0.5), option(0.5)]
    assert best_choices([120] * 4, [same, same, same], [None] * 3) == [0, 0, 0]


def test_one_song_has_no_transitions():
    assert best_choices([120], [], []) == []
