"""Which of its five variants every transition of a set gets.

In a song in the middle of a set two transitions have to fit: the one that leads into it and
the one that leaves it. The variants are chosen so that this works for every song and the sum
of the scores is as high as possible.
"""

from dataclasses import dataclass

WINDOW_BARS = 4  # bars rendered around a transition: before A's exit bar and after the mix
ALONE_BARS = 4  # a song plays at least this many bars between its two windows


@dataclass(frozen=True)
class Option:
    """What we need to know of one variant."""

    exit_bar: int
    entry_bar: int
    length_bars: int
    b_rate: float
    score: float


def has_room(before: Option, after: Option, bpm_a: float, bpm_b: float) -> bool:
    """Do both transitions fit in the song between them?

    `before` leads from a song at bpm_a into the song at bpm_b, and `after` leaves that song.
    """
    # The window is counted in bars of A. B plays faster or slower, so other bars of B pass.
    b_bars_per_bar = before.b_rate * bpm_b / bpm_a
    window_end = before.entry_bar + (before.length_bars + WINDOW_BARS) * b_bars_per_bar
    alone = after.exit_bar - WINDOW_BARS - window_end
    return alone >= ALONE_BARS - 0.01  # b_rate and the BPM are rounded


def best_choices(
    bpms: list[float], options: list[list[Option]], picks: list[int | None]
) -> list[int] | None:
    """The index of one option per transition, or None if no combination fits.

    options[i] and picks[i] belong to the transition from song i into song i + 1. A pick is
    always respected.

    Dynamic programming: for every option we keep only the best chain of choices that ends
    with it. The next transition only has to fit the last choice of a chain, so the best chain
    of all is always among the ones we extend.
    """
    chains = [(0.0, [])]  # (sum of the scores, indexes chosen so far)
    for i, (choices, pick) in enumerate(zip(options, picks, strict=True)):
        longer = []
        for k, option in enumerate(choices):
            if pick is not None and k != pick:
                continue
            fitting = [
                (total, chain)
                for total, chain in chains
                if i == 0 or has_room(options[i - 1][chain[-1]], option, bpms[i - 1], bpms[i])
            ]
            if fitting:
                # max keeps the first of equal ones, so the lower index wins a tie.
                total, chain = max(fitting, key=lambda c: c[0])
                longer.append((total + option.score, [*chain, k]))
        chains = longer
    return max(chains, key=lambda c: c[0])[1] if chains else None
