"""Every possible transition for a pair of tracks.

A is left at a phrase start in its last third, and B starts at a phrase start in its first
third. Each pair of points is combined with each technique and length that fits there.
"""

from math import ceil

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.bars import has_vocals
from downbeat.analysis.grid import BARS_PER_PHRASE
from downbeat.mixing.plan import Candidate
from downbeat.mixing.structure import phrase_starts
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import Tempo


def exit_bars(a: Analysis) -> list[int]:
    starts = [bar for bar in phrase_starts(a) if bar >= BARS_PER_PHRASE]
    late = [bar for bar in starts if bar >= len(a.bars) * 2 / 3]
    return late if len(late) >= 2 else starts[-2:]  # a short track may have only one


def entry_bars(b: Analysis) -> list[int]:
    return [bar for bar in phrase_starts(b) if bar <= len(b.bars) / 3]


def bars_together(candidate: Candidate, tempo: Tempo) -> tuple[np.ndarray, np.ndarray]:
    """The bars of A and of B that sound at the same time, one pair per bar of A."""
    steps = np.arange(candidate.length_bars)
    b_steps = (steps * tempo.b_beats_per_beat).astype(int)
    return candidate.exit_bar + steps, candidate.entry_bar + b_steps


def vocal_clash_bars(a: Analysis, b: Analysis, candidate: Candidate, tempo: Tempo) -> int:
    """How many bars have vocals in both tracks at once."""
    bars_a, bars_b = bars_together(candidate, tempo)
    return int((has_vocals(a.bar_levels)[bars_a] & has_vocals(b.bar_levels)[bars_b]).sum())


def find_candidates(a: Analysis, b: Analysis, tempo: Tempo) -> list[Candidate]:
    found = []
    for name, technique in TECHNIQUES.items():
        if technique.overlaps and not tempo.matched:
            continue
        for length in technique.lengths:
            # B must keep playing for at least a phrase after the mix.
            b_needs = ceil(length * tempo.b_beats_per_beat) + BARS_PER_PHRASE
            for exit_bar in exit_bars(a):
                if exit_bar + length > len(a.bars):
                    continue
                for entry_bar in entry_bars(b):
                    if entry_bar + b_needs > len(b.bars):
                        continue
                    c = Candidate(name, exit_bar, entry_bar, length)
                    # A short blend leaves no time to hide two singers.
                    if name == "short_blend" and vocal_clash_bars(a, b, c, tempo):
                        continue
                    found.append(c)
    return found
