"""B0, the rule-based score: six hand-weighted terms, each with a reason in plain words.

This is the baseline that the trained model has to beat, and the fallback without it.
Every term gives 0 (bad) to 1 (good). The score is their weighted average. The weights and
the numbers in the tables are starting values, tuned by listening.
"""

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.bars import has_vocals
from downbeat.analysis.grid import BARS_PER_PHRASE
from downbeat.analysis.key import camelot_distance
from downbeat.mixing.candidates import bars_together, vocal_clash_bars
from downbeat.mixing.plan import Candidate, Reason
from downbeat.mixing.structure import is_section_start, section_at
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import Tempo

WEIGHTS = {
    "key": 0.20,
    "tempo": 0.15,
    "sections": 0.20,
    "vocals": 0.20,
    "energy": 0.15,
    "style": 0.10,
}

KEY_SCORES = [1.0, 0.9, 0.5, 0.2]  # by Camelot distance, 0 from 4 steps on

# How well a section works while the other track plays over it.
BLEND_OUT = {"outro": 1.0, "instrumental": 0.7, "break": 0.7, "bridge": 0.6, "solo": 0.5}
BLEND_IN = {"intro": 1.0, "instrumental": 0.7, "break": 0.6, "verse": 0.4}
# How well a section works as the first thing heard after a sudden switch.
DROP_IN = {"chorus": 1.0, "instrumental": 0.8, "verse": 0.7, "solo": 0.6}
OTHER_SECTION = 0.3
UNKNOWN_SECTION = 0.5

# How DJs usually mix: long blends in electronic music, quick switches in vocal genres.
STYLE = {  # technique: (electronic, vocal genres, unknown)
    "eq_blend": (1.0, 0.3, 0.7),
    "bass_swap": (1.0, 0.4, 0.7),
    "filter_sweep": (0.8, 0.6, 0.7),
    "short_blend": (0.6, 1.0, 0.7),
    "cut": (0.4, 1.0, 0.7),
    "echo_out": (0.6, 0.9, 0.7),
    "filter_drop": (0.6, 0.7, 0.7),
}
VOCAL_GENRES = ("pop", "hiphop", "rnb", "latin")

VOCAL_CLASH_LIMIT = 4  # bars of two singers at once that score 0
ENERGY_LIMIT = 12.0  # dB jump in level that scores 0


def key_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    steps = camelot_distance(a.camelot, b.camelot)
    score = KEY_SCORES[steps] if steps < len(KEY_SCORES) else 0.0
    if steps == 0:
        text = f"Both tracks are in the same key ({a.camelot})."
    elif steps == 1:
        text = f"The keys {a.camelot} and {b.camelot} are neighbours and fit together."
    else:
        text = f"The keys {a.camelot} and {b.camelot} are {steps} steps apart and may clash"
        if c.length_bars:
            text += "."
        else:
            text += ", but the tracks don't play together."
    if not c.length_bars:
        score = 0.5 + score / 2  # a key change matters less without an overlap
    return score, text


def tempo_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    if not tempo.matched:
        # An echo covers the change of tempo best, a bare cut the least.
        score = {"echo_out": 0.7, "filter_drop": 0.6}.get(c.technique, 0.5)
        return score, f"{tempo.problem}, so B starts at its own speed."
    score = 1 - 0.5 * abs(tempo.change) / tempo.limit
    if abs(tempo.change) < 0.0005:
        text = "B keeps its own speed."
    else:
        text = f"B plays {abs(tempo.change):.1%} {'faster' if tempo.change > 0 else 'slower'}."
    if tempo.b_beats_per_beat == 2:
        text += " Two beats of B fit in one beat of A."
    elif tempo.b_beats_per_beat == 0.5:
        text += " One beat of B lasts two beats of A."
    return score, text


def section_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    out, into = section_at(a, c.exit_bar), section_at(b, c.entry_bar)
    if out is None or into is None:
        return UNKNOWN_SECTION, "The sections of one track are unknown."
    if c.length_bars:
        score = (BLEND_OUT.get(out, OTHER_SECTION) + BLEND_IN.get(into, OTHER_SECTION)) / 2
        return score, f"The {into} of B comes in over the {out} of A."
    ends = is_section_start(a, c.exit_bar)
    starts = is_section_start(b, c.entry_bar)
    score = (1.0 if ends else 0.4) / 2
    score += DROP_IN.get(into, OTHER_SECTION) * (1.0 if starts else 0.7) / 2
    left = "at the end of a section" if ends else "in the middle of a section"
    entered = "at the start of its" if starts else "inside its"
    return score, f"A stops {left}, and B starts {entered} {into}."


def vocal_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    if c.length_bars:
        clash = vocal_clash_bars(a, b, c, tempo)
        if not clash:
            return 1.0, "The vocals never overlap."
        bars = "1 bar" if clash == 1 else f"{clash} bars"
        return max(0.0, 1 - clash / VOCAL_CLASH_LIMIT), f"Both tracks have vocals in {bars}."
    if has_vocals(a.bar_levels)[c.exit_bar - 1]:
        return 0.6, "A has vocals right before the switch, so a line may be cut off."
    return 1.0, "A has no vocals right before the switch."


def level(track: Analysis, bars: np.ndarray) -> np.ndarray:
    """Level in dB of each bar, all frequencies together."""
    bars = bars[bars < len(track.bars)]
    return 10 * np.log10((10 ** (np.array(track.bar_levels)[bars, :3] / 10)).sum(axis=1))


def energy_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    phrase = np.arange(BARS_PER_PHRASE)
    before = level(a, c.exit_bar - 1 - phrase).mean()
    b_end = c.entry_bar + int(c.length_bars * tempo.b_beats_per_beat)
    jump = level(b, b_end + phrase).mean() - before

    hole = 0.0  # how far the louder of the two tracks falls below the level before the mix
    if c.length_bars:
        bars_a, bars_b = bars_together(c, tempo)
        hole = min(0.0, np.maximum(level(a, bars_a), level(b, bars_b)).mean() - before)

    score = max(0.0, 1 - max(abs(jump), abs(hole)) / ENERGY_LIMIT)
    if abs(hole) > max(abs(jump), 3):
        text = f"The music gets {abs(hole):.0f} dB quieter during the mix."
    elif abs(jump) <= 3:
        text = "The energy stays about the same."
    else:
        text = f"B is {abs(jump):.0f} dB {'louder' if jump > 0 else 'quieter'} after the mix."
    return score, text


def style_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    genres = (a.genre_group, b.genre_group)
    electronic, vocal, unknown = STYLE[c.technique]
    name = TECHNIQUES[c.technique].name
    if any(g in VOCAL_GENRES for g in genres):
        score, kind = vocal, "songs with vocals"
    elif genres == ("edm", "edm"):
        score, kind = electronic, "electronic music"
    else:
        return unknown, f"{name} works in most genres."
    if score >= 0.8:
        return score, f"{name} is a usual choice for {kind}."
    if score >= 0.5:
        return score, f"{name} can work for {kind}."
    return score, f"{name} is unusual for {kind}."


TERMS = {
    "key": key_term,
    "tempo": tempo_term,
    "sections": section_term,
    "vocals": vocal_term,
    "energy": energy_term,
    "style": style_term,
}


def score_candidate(
    a: Analysis, b: Analysis, candidate: Candidate, tempo: Tempo
) -> tuple[float, list[Reason]]:
    reasons = []
    for name, term in TERMS.items():
        score, text = term(a, b, candidate, tempo)
        reasons.append(Reason(name, round(float(score), 3), text))
    total = sum(WEIGHTS[r.term] * r.score for r in reasons)
    return round(total, 4), reasons
