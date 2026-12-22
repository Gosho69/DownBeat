"""The data the mixer passes around.

Beat 0 of a plan is the moment track B starts, on the first beat of A's exit bar. Beats are
counted at A's tempo, and negative beats are before B starts.

Controls go from 0 to 1, like the hardware:
    volume           0 = fader down, 1 = fader up
    low, mid, high   0 = knob fully left (off), 1 = 12 o'clock (unchanged)
    filter           0 = off, 1 = knob fully right (only the highs are left)
    echo             0 = off, 1 = on
"""

from dataclasses import asdict, dataclass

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


@dataclass(frozen=True)
class Candidate:
    technique: str
    exit_bar: int  # bar of A where B starts, index into Analysis.bars
    entry_bar: int  # bar of B it starts from
    length_bars: int  # how long both tracks play together, in bars of A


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

    def to_dict(self) -> dict:
        return asdict(self)
