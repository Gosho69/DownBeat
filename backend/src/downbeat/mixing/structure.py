"""Where phrases and sections start. Bars are indexes into Analysis.bars."""

from downbeat.analysis import Analysis
from downbeat.analysis.grid import BARS_PER_PHRASE

SHORTEST_PHRASE = 4  # bars


def phrase_starts(track: Analysis) -> list[int]:
    """Every 8th bar, counted from the start of the track.

    A section that starts off this count (a song with a 4 bar intro) restarts it. The section
    model sometimes misses by one bar, so a section that is one bar off only restarts the
    count if the next section starts a multiple of 4 bars after it.
    """
    firsts = [s.first_bar for s in track.sections]
    edges = [0]  # the bars where the count (re)starts
    for i, first in enumerate(firsts):
        off = (first - edges[-1]) % BARS_PER_PHRASE
        one_bar_off = off in (1, BARS_PER_PHRASE - 1)
        confirmed = i + 1 < len(firsts) and (firsts[i + 1] - first) % SHORTEST_PHRASE == 0
        if off and (confirmed or not one_bar_off):
            edges.append(first)

    starts = []
    for begin, end in zip(edges, [*edges[1:], len(track.bars)], strict=True):
        starts += range(begin, end, BARS_PER_PHRASE)
        if end in edges and end - starts[-1] < SHORTEST_PHRASE and starts[-1] != begin:
            starts.pop()  # only a few bars are left before the count restarts
    return starts


def section_starts(track: Analysis) -> list[int]:
    """The phrases that start a section, which is where a DJ would mix.

    A section that the model put one bar beside a phrase counts as starting with that phrase.
    """
    firsts = [s.first_bar for s in track.sections]
    return [bar for bar in phrase_starts(track) if any(abs(f - bar) <= 1 for f in firsts)]


def section_at(track: Analysis, bar: int) -> str | None:
    """Label of the section playing from this bar on, None if the sections are unknown."""
    # Look one bar later, so a section that starts one bar late still counts.
    bar = min(bar + 1, len(track.bars) - 1)
    for s in track.sections:
        if s.first_bar <= bar < s.first_bar + s.n_bars:
            return s.label
    return None


def is_section_start(track: Analysis, bar: int) -> bool:
    return bar in section_starts(track)
