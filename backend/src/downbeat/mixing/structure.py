"""Where phrases and sections start. Bars are indexes into Analysis.bars."""

from downbeat.analysis import Analysis
from downbeat.analysis.grid import BARS_PER_PHRASE


def phrase_starts(track: Analysis) -> list[int]:
    """Every 8th bar, counted from the start of the track.

    A section that starts off this count (a song with a 4 bar intro) restarts it. One bar
    off is ignored, because the section model often misses by one bar.
    """
    counts_from = {0: 0}  # the count that applies from each section's first bar
    first = 0
    for section in track.sections:
        off = (section.first_bar - first) % BARS_PER_PHRASE
        if min(off, BARS_PER_PHRASE - off) > 1:
            first = section.first_bar
            counts_from[first] = first

    starts = []
    edges = [*counts_from, len(track.bars)]
    for begin, end in zip(edges, edges[1:], strict=False):
        starts += range(begin, end, BARS_PER_PHRASE)
    return starts


def section_at(track: Analysis, bar: int) -> str | None:
    """Label of the section playing from this bar on, None if the sections are unknown."""
    # Look one bar later, so a section that starts one bar late still counts.
    bar = min(bar + 1, len(track.bars) - 1)
    for s in track.sections:
        if s.first_bar <= bar < s.first_bar + s.n_bars:
            return s.label
    return None


def is_section_start(track: Analysis, bar: int) -> bool:
    return any(abs(s.first_bar - bar) <= 1 for s in track.sections)
