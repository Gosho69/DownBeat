"""How well two songs belong together: pace, drums, brightness, timbre and mood.

DJs mostly mix songs that are close in style, meaning timbre, mood and energy together
(Vande Veire & De Bie, 2018). Every part gives 1 for "the same" down to 0 for "far apart",
and the fit is their plain average.

This is a guess from the sound. Major against minor is the only sign of happy or sad we use.
"""

from dataclasses import dataclass

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.bars import COLUMNS, total_level
from downbeat.analysis.key import camelot_distance
from downbeat.mixing.tempo import match_tempo

GOOD_FIT = 0.6  # below this the songs need a gentle transition
MAX_KEY_STEPS = 1  # same key, a neighbour on the Camelot wheel, or its major or minor

# The difference that scores 0.
PACE_LIMIT = 0.5  # octaves of tempo. 60 and 120 BPM feel alike, so this is the most possible
DRUMS_LIMIT = 12.0  # dB
BRIGHTNESS_LIMIT = 12.0  # dB
TIMBRE_LIMIT = 5.0  # dB
OTHER_MODE = 0.3  # one song in major, the other in minor

SILENT_DB = -30.0  # quieter than this under the full mix can't be heard


@dataclass
class Fit:
    score: float
    parts: dict[str, float]
    problems: list[str]  # what is far apart, in words


def share_of_mix(track: Analysis, column: str) -> float:
    """Level of one column against the full mix in dB, over the louder half of the bars."""
    levels = np.array(track.bar_levels)
    total = total_level(levels)
    loud = total >= np.median(total)
    return max(float((levels[loud, COLUMNS.index(column)] - total[loud]).mean()), SILENT_DB)


def closeness(difference: float, limit: float) -> float:
    return max(0.0, 1 - abs(difference) / limit)


def song_fit(a: Analysis, b: Analysis) -> Fit:
    octaves = np.log2(b.bpm / a.bpm)
    pace = octaves - round(octaves)
    drums = share_of_mix(b, "drums") - share_of_mix(a, "drums")
    bright = share_of_mix(b, "high") - share_of_mix(a, "high")
    parts = {
        "pace": closeness(pace, PACE_LIMIT),
        "drums": closeness(drums, DRUMS_LIMIT),
        "brightness": closeness(bright, BRIGHTNESS_LIMIT),
        "mood": 1.0 if a.camelot[-1] == b.camelot[-1] else OTHER_MODE,
    }
    if a.timbre and b.timbre:
        difference = np.sqrt(np.mean((np.array(a.timbre) - b.timbre) ** 2))
        parts["timbre"] = closeness(difference, TIMBRE_LIMIT)

    words = {
        "pace": "the pace is different",
        "drums": f"B has {'stronger' if drums > 0 else 'weaker'} drums",
        "brightness": f"B sounds {'brighter' if bright > 0 else 'darker'}",
        "mood": "one is in major and the other in minor",
        "timbre": "the sound is different",
    }
    problems = [words[name] for name, score in parts.items() if score < 0.5]
    return Fit(float(np.mean(list(parts.values()))), parts, problems)


def match_problems(a: Analysis, b: Analysis) -> list[str]:
    """Why we don't recommend mixing these two songs. Empty for a good match.

    A good match has beats that can be matched, keys that are the same or neighbours on the
    Camelot wheel, and a good fit. In three listening checks 22 of 24 mixes with matching beats
    were playable, and 42 of 72 of the others. The mixer still mixes any two songs.
    """
    problems = []
    tempo = match_tempo(a, b)
    if not tempo.matched:
        problems.append(tempo.problem.replace("The tempo", "the tempo").replace("It is", "it is"))
    if camelot_distance(a.camelot, b.camelot) > MAX_KEY_STEPS:
        problems.append(f"the keys {a.camelot} and {b.camelot} are too far apart")
    fit = song_fit(a, b)
    if fit.score < GOOD_FIT:
        problems += fit.problems or ["the songs are too different"]
    return problems
