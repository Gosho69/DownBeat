"""The data the mixer passes around.

Beat 0 of a plan is the first beat of A's exit bar and of B's entry bar. Beats are counted at
A's tempo, and negative beats are before that moment. B starts there, or a few bars earlier
(the lead) if it is faded in under the end of A.

Controls go from 0 to 1, like the hardware:
    volume           0 = fader down, 1 = fader up
    low, mid, high   0 = knob fully left (off), 1 = 12 o'clock (unchanged)
    filter           0 = off, 1 = knob fully right (only the highs are left)
    echo             0 = off, 1 = on
"""

from dataclasses import asdict, dataclass

import numpy as np

BEATS_PER_BAR = 4
START = {"volume": 1, "low": 1, "mid": 1, "high": 1, "filter": 0, "echo": 0}


@dataclass
class Ramp:
    """One move of one control. A move with start == end is a quick flick."""

    deck: str  # "A" or "B"
    control: str
    start: float  # beats
    end: float
    from_value: float
    to_value: float


def positions(ramps: list[Ramp], control: str, beats: np.ndarray, flick: float) -> np.ndarray:
    """Position of one control at every sample. It stays still between its moves."""
    moves = [r for r in ramps if r.control == control]
    if not moves:
        return np.full(len(beats), float(START[control]))
    x, y = [], []
    for r in moves:
        x += [min(r.start, r.end - flick), r.end]
        y += [r.from_value, r.to_value]
    return np.interp(beats, x, y)


def gain(position: np.ndarray) -> np.ndarray:
    """Fader or knob position (0-1) to gain.

    On this curve two positions that add up to 1 give gains whose squares add up to 1. So
    when one track fades out while the other fades in, the total power stays the same.
    """
    return np.sin(position * np.pi / 2)


@dataclass(frozen=True)
class Candidate:
    technique: str
    exit_bar: int  # bar of A where B comes in, index into Analysis.bars
    entry_bar: int  # bar of B that lands on it
    length_bars: int  # how long both tracks play together from there, in bars of A
    lead_bars: int = 0  # how long B is faded in before that, in bars of A


@dataclass
class Reason:
    term: str
    score: float  # 0 = bad, 1 = good
    text: str


@dataclass
class MixPlan:
    a: str  # file of track A
    b: str
    technique: str
    exit_bar: int
    entry_bar: int
    length_bars: int
    b_rate: float  # playback speed of B, 1.016 = 1.6 % faster
    b_beats_per_beat: float  # 1, or 2 and 0.5 for a half/double time mix
    ramps: list[Ramp]
    score: float
    scored_by: str
    reasons: list[Reason]
    difficulty: str
    tutorial: list[str]
    lead_bars: int = 0  # bars of B that play before its entry bar
    lead_beats: float = 0.0  # the same time in beats of A
    beats_match: bool = True  # False if B plays at its own speed

    def to_dict(self) -> dict:
        return asdict(self)
