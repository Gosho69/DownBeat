"""Every possible transition for a pair of tracks.

A is left at a section start in its last third, and B starts at a section start in its first
third. A blend may also start earlier in B, so that it ends where a section of B starts. Each
pair of points is combined with each technique and length that fits there.
"""

from itertools import product
from math import ceil

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.bars import has_vocals, total_level
from downbeat.analysis.grid import BARS_PER_PHRASE
from downbeat.analysis.key import camelot_distance
from downbeat.mixing.plan import Candidate
from downbeat.mixing.structure import phrase_starts, section_starts
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import Tempo

QUIET_DB = 6.0  # this far below the song's usual level, the end of A leaves a hole
QUIET_START_DB = 8.0  # the same for the first bars of B, which may start a little softer
KEY_CLASH = 3  # Camelot steps from which two songs only play together for a short time
SHORT_BARS = 8


def late_phrases(a: Analysis) -> list[int]:
    starts = [bar for bar in phrase_starts(a) if bar >= BARS_PER_PHRASE]
    late = [bar for bar in starts if bar >= len(a.bars) * 2 / 3]
    return late if len(late) >= 2 else starts[-2:]  # a short track may have only one


def early_phrases(b: Analysis) -> list[int]:
    return [bar for bar in phrase_starts(b) if bar <= len(b.bars) / 3]


def exit_bars(a: Analysis) -> list[int]:
    """Late section starts of A, or late phrase starts if there are fewer than two."""
    sections = [bar for bar in section_starts(a) if bar >= len(a.bars) * 2 / 3]
    return sections if len(sections) >= 2 else late_phrases(a)


def entry_bars(b: Analysis) -> list[int]:
    """Early section starts of B, or early phrase starts if there are fewer than two."""
    sections = [bar for bar in section_starts(b) if bar <= len(b.bars) / 3]
    return sections if len(sections) >= 2 else early_phrases(b)


def blend_entries(b: Analysis, b_bars: float) -> list[int]:
    """Entries for a blend that lasts b_bars of B, with those that end at a section start."""
    ends = [bar for bar in section_starts(b) if b_bars <= bar <= len(b.bars) / 3]
    early = [bar - int(b_bars) for bar in ends]
    sings = has_vocals(b.bar_levels)
    # These can be anywhere in a section, so leave out those in the middle of a sung line.
    early = [bar for bar in early if bar == 0 or not (sings[bar - 1] and sings[bar])]
    return sorted({*entry_bars(b), *early})


def blend_exits(a: Analysis, length: int) -> list[int]:
    """Exits with room for a blend. Phrase starts if all late sections start too late for it."""
    for exits in (exit_bars(a), late_phrases(a)):
        fits = [bar for bar in exits if bar + length <= len(a.bars)]
        if fits:
            return fits
    return []


def loud_exits(a: Analysis) -> list[int]:
    """Exits where A plays at its usual level until the end, so a switch leaves no hole."""
    levels = total_level(a.bar_levels)
    enough = np.median(levels) - QUIET_DB
    for exits in (exit_bars(a), late_phrases(a)):
        loud = [bar for bar in exits if levels[bar - 2 : bar].min() >= enough]
        if len(loud) >= 2:
            return loud
    return exit_bars(a)


def loud_entries(b: Analysis) -> list[int]:
    """Entries where B plays at its usual level at once, for a switch without a blend."""
    levels = total_level(b.bar_levels)
    enough = np.median(levels) - QUIET_START_DB
    for entries in (entry_bars(b), early_phrases(b)):
        loud = [bar for bar in entries if levels[bar : bar + 4].min() >= enough]
        if len(loud) >= 2:
            return loud
    return entry_bars(b)


def b_lead(candidate: Candidate, tempo: Tempo) -> int:
    """Whole bars of B that cover the lead."""
    return ceil(candidate.lead_bars * tempo.b_bars_per_bar - 1e-6)


def bars_together(candidate: Candidate, tempo: Tempo) -> tuple[np.ndarray, np.ndarray]:
    """The bars of A and of B that sound at the same time, one pair per bar of A."""
    steps = np.arange(-candidate.lead_bars, candidate.length_bars)
    b_steps = np.floor(steps * tempo.b_bars_per_bar).astype(int)
    return candidate.exit_bar + steps, candidate.entry_bar + b_steps


def vocal_clash_bars(a: Analysis, b: Analysis, candidate: Candidate, tempo: Tempo) -> int:
    """How many bars of A have vocals in both tracks at once."""
    # Look twice per bar of A, because two bars of B pass in it when B is in double time.
    steps = np.arange(-candidate.lead_bars, candidate.length_bars, 0.5)
    bars_a = candidate.exit_bar + np.floor(steps).astype(int)
    bars_b = candidate.entry_bar + np.floor(steps * tempo.b_bars_per_bar).astype(int)
    both = has_vocals(a.bar_levels)[bars_a] & has_vocals(b.bar_levels)[bars_b]
    return len(set(bars_a[both]))


def find_candidates(a: Analysis, b: Analysis, tempo: Tempo) -> list[Candidate]:
    found = []
    b_sings = has_vocals(b.bar_levels)
    keys_clash = camelot_distance(a.camelot, b.camelot) >= KEY_CLASH
    for name, technique in TECHNIQUES.items():
        if technique.overlaps and not tempo.matched:
            continue
        for length, lead in product(technique.lengths, technique.leads):
            if keys_clash and length > SHORT_BARS:
                continue
            b_bars = length * tempo.b_beats_per_beat
            if technique.overlaps:
                exits, entries = blend_exits(a, length), blend_entries(b, b_bars)
            else:
                exits, entries = loud_exits(a), loud_entries(b)
            # B must keep playing for at least a phrase after the mix.
            b_needs = ceil(b_bars) + BARS_PER_PHRASE
            for exit_bar in exits:
                if exit_bar + length > len(a.bars):
                    continue
                for entry_bar in entries:
                    if entry_bar + b_needs > len(b.bars):
                        continue
                    c = Candidate(name, exit_bar, entry_bar, length, lead)
                    b_first = entry_bar - b_lead(c, tempo)
                    # Never fade B in while it is singing: that starts in the middle of a line.
                    if b_first < 0 or b_sings[b_first:entry_bar].any():
                        continue
                    # A short blend leaves no time to hide two singers.
                    if name == "short_blend" and vocal_clash_bars(a, b, c, tempo):
                        continue
                    found.append(c)
    return found
