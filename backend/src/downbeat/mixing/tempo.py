"""Tempo policy: can the beats of A and B be matched, and at what speed does B play?

B is stretched to A's tempo if it needs only a small change. How much a song can be
stretched before it sounds wrong depends on the genre: least for hip-hop, most for
electronic music (Chen & Wang, 2017). The limits are our starting values, tuned by ear.

If the beats can't be matched, B plays at its own speed. Then it is only
faded in under the last bars of A, without its bass, and never blended.
"""

from dataclasses import dataclass

from downbeat.analysis import MIN_AGREEMENT, Analysis

MAX_STRETCH = {"hiphop": 0.04, "pop": 0.05, "rnb": 0.05, "latin": 0.06, "edm": 0.08}
DEFAULT_MAX_STRETCH = 0.06  # tracks with no genre (user uploads)


@dataclass
class Tempo:
    rate: float  # playback speed of B
    b_beats_per_beat: float  # beats of B in one beat of A: 1, 2 or 0.5
    change: float  # speed change B would need to match A, 0.016 = 1.6 % faster
    limit: float
    problem: str  # why the beats can't be matched, empty if they can
    b_bars_per_bar: float  # bars of B that pass in one bar of A

    @property
    def matched(self) -> bool:
        return not self.problem


def match_tempo(a: Analysis, b: Analysis) -> Tempo:
    # 64 and 128 BPM fit too: two beats of B in every beat of A. Take the smallest change.
    change, beats = min(
        ((a.bpm * beats / b.bpm - 1, beats) for beats in (1, 2, 0.5)), key=lambda c: abs(c[0])
    )
    limit = MAX_STRETCH.get(b.genre_group or "", DEFAULT_MAX_STRETCH)

    problem = ""
    if not (a.steady_tempo and b.steady_tempo):
        problem = "The tempo of one track drifts"
    elif min(a.downbeat_agreement, b.downbeat_agreement) < MIN_AGREEMENT:
        problem = "It is not certain where the bars of one track start"
    elif abs(change) > limit:
        problem = f"{a.bpm:.0f} and {b.bpm:.0f} BPM are too far apart"
    if problem:
        return Tempo(1.0, 1, change, limit, problem, b.bpm / a.bpm)
    return Tempo(1 + change, beats, change, limit, "", beats)
