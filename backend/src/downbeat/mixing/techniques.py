"""The seven techniques as moves of the faders and knobs.

Four of them play both tracks at once, so they need matched beats. In those only one track
has its LOW on at a time, because two basslines together sound muddy. The other three
switch from A to B in one moment and work at any tempo. Echo out and filter and drop can fade
B in without its bass during the last bars of A (the lead), so there is no hole before it.
"""

from collections.abc import Callable
from dataclasses import dataclass

from downbeat.mixing.plan import BEATS_PER_BAR, Ramp

HALF_FILTER = 0.7  # A loses its bass and body (below 500 Hz) but can still be heard


@dataclass
class Technique:
    name: str
    difficulty: str
    lengths: tuple[int, ...]  # bars both tracks play together, (0,) = they don't
    ramps: Callable[[int], list[Ramp]]  # the moves for an overlap or lead of that many beats
    leads: tuple[int, ...] = (0,)  # bars B can be faded in before the switch

    @property
    def overlaps(self) -> bool:
        return self.lengths != (0,)


def swap_lows(beat: float) -> list[Ramp]:
    """A's bass out and B's bass in, within the beat before `beat`."""
    return [Ramp("A", "low", beat - 1, beat, 1, 0), Ramp("B", "low", beat - 1, beat, 0, 1)]


def fade_in(beats: int) -> list[Ramp]:
    """B's fader comes up before the switch. Its bass comes in on the switch."""
    if not beats:
        return []
    return [Ramp("B", "volume", -beats, 0, 0, 1), Ramp("B", "low", -1, 0, 0, 1)]


def eq_blend(beats: int) -> list[Ramp]:
    quarter, half = beats // 4, beats // 2
    return [
        Ramp("B", "volume", 0, half, 0, 1),
        Ramp("A", "low", half, half + quarter, 1, 0),
        Ramp("B", "low", half, half + quarter, 0, 1),
        Ramp("A", "mid", half, half + quarter, 1, 0),
        Ramp("A", "volume", half + quarter, beats, 1, 0),
    ]


def bass_swap(beats: int) -> list[Ramp]:
    half = beats // 2
    return [
        Ramp("B", "volume", 0, half, 0, 1),
        *swap_lows(half),
        Ramp("A", "volume", half, beats, 1, 0),
    ]


def filter_sweep(beats: int) -> list[Ramp]:
    half = beats // 2
    return [
        Ramp("B", "volume", 0, half, 0, 1),
        *swap_lows(half),
        Ramp("A", "filter", half, beats, 0, 1),
        Ramp("A", "volume", beats - BEATS_PER_BAR, beats, 1, 0),
    ]


def short_blend(beats: int) -> list[Ramp]:
    return [
        Ramp("B", "volume", 0, beats, 0, 1),
        Ramp("A", "volume", 0, beats, 1, 0),
        *swap_lows(beats // 2),
    ]


def cut(beats: int) -> list[Ramp]:
    return [Ramp("A", "volume", 0, 0, 1, 0)]


def echo_out(beats: int) -> list[Ramp]:
    # Without B under it, A keeps its bass until the echo starts, or a hole opens.
    bass_out = -BEATS_PER_BAR if beats else -1
    return [
        Ramp("A", "low", bass_out, bass_out, 1, 0),
        Ramp("A", "echo", -1, -1, 0, 1),
        Ramp("A", "volume", 0, 0, 1, 0),
        *fade_in(beats),
    ]


def filter_drop(beats: int) -> list[Ramp]:
    return [
        Ramp("A", "filter", -4 * BEATS_PER_BAR, 0, 0, HALF_FILTER),
        Ramp("A", "volume", 0, 0, 1, 0),
        *fade_in(beats),
    ]


TECHNIQUES = {
    "eq_blend": Technique("EQ blend", "Advanced", (16, 32), eq_blend),
    "bass_swap": Technique("Bass swap", "Intermediate", (16,), bass_swap),
    "filter_sweep": Technique("Filter sweep", "Intermediate", (8,), filter_sweep),
    "short_blend": Technique("Short blend", "Beginner", (4, 8), short_blend),
    "cut": Technique("Cut on the one", "Beginner", (0,), cut),
    "echo_out": Technique("Echo out", "Intermediate", (0,), echo_out, leads=(0, 2, 4)),
    "filter_drop": Technique("Filter and drop", "Beginner", (0,), filter_drop, leads=(0, 2, 4)),
}
