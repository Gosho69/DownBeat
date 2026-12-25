"""B0, the rule-based score: eight hand-weighted terms, each with a reason in plain words.

This is the baseline that the trained model has to beat, and the fallback without it.
Every term gives 0 (bad) to 1 (good). The score is their weighted average. The weights and
the numbers in the tables are starting values, tuned by listening.
"""

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.bars import COLUMNS, has_vocals, total_level
from downbeat.analysis.grid import BARS_PER_PHRASE
from downbeat.analysis.key import camelot_distance
from downbeat.mixing.candidates import bars_together, vocal_clash_bars
from downbeat.mixing.fit import GOOD_FIT, song_fit
from downbeat.mixing.plan import BEATS_PER_BAR, Candidate, Reason, positions
from downbeat.mixing.structure import is_section_start, section_at
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import Tempo
from downbeat.mixing.tutorial import join
from downbeat.render.effects import gain

WEIGHTS = {
    "fit": 0.15,
    "key": 0.15,
    "tempo": 0.05,
    "sections": 0.20,
    "vocals": 0.10,
    "energy": 0.10,
    "build": 0.20,
    "style": 0.05,
}

KEY_SCORES = [1.0, 0.9, 0.5, 0.2]  # by Camelot distance, 0 from 4 steps on

# How well a section works while the other track plays over it.
BLEND_OUT = {
    "outro": 1.0,
    "chorus": 0.7,
    "instrumental": 0.7,
    "break": 0.7,
    "bridge": 0.6,
    "solo": 0.5,
}
BLEND_IN = {"intro": 1.0, "chorus": 0.7, "instrumental": 0.7, "break": 0.6, "verse": 0.4}
# How well a section works as the first thing heard after a sudden switch.
DROP_IN = {"chorus": 1.0, "instrumental": 0.8, "verse": 0.7, "solo": 0.6, "intro": 0.4}
OTHER_SECTION = 0.3
UNKNOWN_SECTION = 0.5
ENDS_INSIDE = 0.6  # share of the score left if a blend ends inside a section or in B's intro
# One bad flaw spoils a mix, so it must not win with its other terms: under SERIOUS in vocals
# or energy (three bars of two singers, a hole of over 8 dB, or B without its bass or drums
# after the mix) the mix keeps half its score.
SERIOUS = 0.3

# Long blends suit electronic music and shorter ones songs with vocals. The first listening
# check found bare cuts too direct, so no genre prefers them.
STYLE = {  # technique: (electronic, vocal genres, unknown)
    "eq_blend": (1.0, 0.6, 0.7),
    "bass_swap": (1.0, 0.8, 0.7),
    "filter_sweep": (0.8, 0.8, 0.7),
    "short_blend": (0.6, 1.0, 0.7),
    "cut": (0.4, 0.7, 0.6),
    "echo_out": (0.6, 0.8, 0.7),
    "filter_drop": (0.6, 0.7, 0.7),
}
VOCAL_GENRES = ("pop", "hiphop", "rnb", "latin")

VOCAL_CLASH_LIMIT = 4  # bars of two singers at once that score 0
ENERGY_LIMIT = 12.0  # dB jump in level that scores 0
HEARD_DB = -12.0  # drums or bass louder than this against the full mix carry the beat
MISSING_DB = 10.0  # 10 dB less sounds about half as loud, so B sounds thin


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
        elif c.lead_bars:
            text += ", but B has no bass while they play together."
        else:
            text += ", but the tracks don't play together."
    if c.lead_bars:
        score = 0.4 + 0.6 * score
    elif not c.length_bars:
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
        text = f"The {into} of B comes in over the {out} of A"
        b_alone = c.entry_bar + int(c.length_bars * tempo.b_beats_per_beat)
        if not is_section_start(b, b_alone):
            return score * ENDS_INSIDE, f"{text}, and A is gone in the middle of a section of B."
        if section_at(b, b_alone) == "intro":
            return score * ENDS_INSIDE, f"{text}, and A is gone while B is still in its intro."
        return score, f"{text}, and A is gone when the {section_at(b, b_alone)} of B starts."
    ends = is_section_start(a, c.exit_bar)
    starts = is_section_start(b, c.entry_bar)
    score = (1.0 if ends else 0.4) / 2
    score += DROP_IN.get(into, OTHER_SECTION) * (1.0 if starts else 0.7) / 2
    left = "at the end of a section" if ends else "in the middle of a section"
    entered = "at the start of its" if starts else "inside its"
    return score, f"A stops {left}, and B starts {entered} {into}."


def vocal_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    a_sings = has_vocals(a.bar_levels)[c.exit_bar - 1]
    b_sings = has_vocals(b.bar_levels)
    if c.length_bars or c.lead_bars:
        clash = vocal_clash_bars(a, b, c, tempo)
        if not clash:
            return 1.0, "The vocals never overlap."
        bars = "1 bar" if clash == 1 else f"{clash} bars"
        return max(0.0, 1 - clash / VOCAL_CLASH_LIMIT), f"Both tracks have vocals in {bars}."
    if c.entry_bar and b_sings[c.entry_bar - 1]:
        return 0.3, "B may start in the middle of a sung line."
    if a_sings:
        return 0.6, "A has vocals right before the switch, so a line may be cut off."
    return 1.0, "No sung line is cut off."


def level(track: Analysis, bars: np.ndarray) -> np.ndarray:
    return total_level(np.array(track.bar_levels)[bars[bars < len(track.bars)]])


def no_bass_level(track: Analysis, bar: int) -> float:
    low, mid, high = track.bar_levels[bar][:3]
    return 10 * np.log10(10 ** (mid / 10) + 10 ** (high / 10))


def blend_levels(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> np.ndarray:
    """Level in dB of both tracks together in every bar of a blend, with the EQ and faders."""
    ramps = TECHNIQUES[c.technique].ramps(c.length_bars * BEATS_PER_BAR)
    middles = (np.arange(c.length_bars) + 0.5) * BEATS_PER_BAR
    power = np.zeros(c.length_bars)
    for deck, track, bars in zip("AB", (a, b), bars_together(c, tempo), strict=True):
        moves = [r for r in ramps if r.deck == deck]
        low, mid, high, knob, fader = (
            positions(moves, control, middles, 0.02)
            for control in ("low", "mid", "high", "filter", "volume")
        )
        # The filter takes the lows and mids away, roughly like turning both knobs down.
        bands = gain(np.stack([low * (1 - knob), mid * (1 - knob), high], axis=1))
        sound = 10 ** (np.array(track.bar_levels)[bars, :3] / 10) * bands**2
        power += sound.sum(axis=1) * gain(fader) ** 2
    return 10 * np.log10(np.maximum(power, 1e-10))


def missing_groove(b: Analysis, first: int) -> tuple[float, str]:
    """How many dB B's bass or drums are under their usual level in the phrase from this bar.

    0 if both are there. Medians, so a break of up to three bars doesn't count.
    """
    levels = np.array(b.bar_levels)
    usual = np.median(levels, axis=0)
    now = np.median(levels[first : first + BARS_PER_PHRASE], axis=0)
    usual_total = np.median(total_level(levels))
    missing = {}
    for name, column in (("bass", COLUMNS.index("low")), ("drums", COLUMNS.index("drums"))):
        less = usual[column] - now[column]
        # A song that never had bass or drums can't lose them.
        if usual[column] - usual_total > HEARD_DB and less >= MISSING_DB:
            missing[name] = less
    return max(missing.values(), default=0.0), " and ".join(missing)


def energy_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    phrase = np.arange(BARS_PER_PHRASE)
    before = level(a, c.exit_bar - 1 - phrase).mean()
    b_end = c.entry_bar + int(c.length_bars * tempo.b_beats_per_beat)
    jump = level(b, b_end + phrase).mean() - before

    hole = 0.0  # how far the music falls below the level around the mix
    if c.length_bars:
        # The quietest two bars, against the quieter of the two songs.
        levels = blend_levels(a, b, c, tempo)
        quietest = min((levels[:-1] + levels[1:]) / 2)
        hole = min(0.0, quietest - min(before, before + jump))

    elif c.technique == "filter_drop":
        # The filter takes A's bass away, so what is left has to be loud enough.
        left = no_bass_level(a, c.exit_bar - 1)
        if c.lead_bars:
            left = max(left, no_bass_level(b, c.entry_bar - 1))
        hole = min(0.0, left - before)

    # With A gone, nothing covers for B if its own bass or drums are out. A song that starts
    # from its beginning hasn't lost them yet: its intro simply builds up.
    missing, parts = missing_groove(b, b_end) if b_end else (0.0, "")

    score = max(0.0, 1 - max(abs(jump), abs(hole), missing) / ENERGY_LIMIT)
    if missing > max(abs(jump), abs(hole)):
        text = f"B has much less {parts} than usual right after the mix."
    elif abs(hole) > max(abs(jump), 3):
        text = f"The music gets {abs(hole):.0f} dB quieter during the mix."
    elif abs(jump) <= 3:
        text = "The energy stays about the same."
    else:
        text = f"B is {abs(jump):.0f} dB {'louder' if jump > 0 else 'quieter'} after the mix."
    return score, text


def drums_heard(track: Analysis, bars: np.ndarray) -> np.ndarray:
    levels = np.array(track.bar_levels)[bars]
    return levels[:, COLUMNS.index("drums")] - total_level(levels) > HEARD_DB


def build_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    if c.length_bars:
        bars = c.length_bars
        return min(1.0, 0.6 + bars / 20), f"B builds up over {bars} bars while A still plays."
    if c.entry_bar == 0:
        return 0.6, "B starts from its own beginning."
    if not c.lead_bars:
        if song_fit(a, b).score < GOOD_FIT:
            return 0.1, "B starts at once, and the songs are too different for that."
        return 0.3, "B starts at once, without a build."
    text = f"B is faded in over the last {c.lead_bars} bars of A"
    bars_a, bars_b = bars_together(c, tempo)
    if not tempo.matched and (drums_heard(a, bars_a) & drums_heard(b, bars_b)).any():
        # Two beats at different speeds: the shorter the better.
        return (0.5 if c.lead_bars == 2 else 0.4), f"{text}, but the two beats don't match."
    return (0.5 if c.lead_bars == 2 else 0.6), f"{text}."


def fit_term(a: Analysis, b: Analysis, c: Candidate, tempo: Tempo) -> tuple[float, str]:
    fit = song_fit(a, b)
    close = fit.score >= GOOD_FIT
    text = f"The songs are {'close' if close else 'far apart'} in energy and mood"
    if fit.problems:
        text += (", but " if close else ": ") + join(fit.problems)
    return fit.score, f"{text}."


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
    "fit": fit_term,
    "key": key_term,
    "tempo": tempo_term,
    "sections": section_term,
    "vocals": vocal_term,
    "energy": energy_term,
    "build": build_term,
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
    if any(r.term in ("vocals", "energy") and r.score < SERIOUS for r in reasons):
        total /= 2
    return round(total, 4), reasons
