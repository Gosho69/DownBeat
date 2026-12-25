"""The mistakes for the training clips: one good transition, with exactly one thing wrong.

    kind      what is wrong                               where
    phrase    B enters 2 or 3 bars off, so its sections   any mix with a section start to hear
              start in the middle of A's phrase
    beats     B's beats are 1/4 to 1/2 beat off           blends, with drums in both songs
    tempo     B is 4 to 7 % too fast or slow, so the      blends, with drums in both songs
              beats drift apart
    key       B is one semitone off, which clashes        blends of 8+ bars in matching keys
    bass      nobody turns a bass down                    blends of 16+ bars, bass in both songs
    vocals    two singers at once                         blends, not for two electronic songs
    downbeat  B comes in 1/2 to 1 1/2 beats off the one   switches, with drums in both songs

Each function gets a good mix and returns the broken version, or None where the mistake can't be
made or couldn't be heard in the clip. A song pair is never swapped for another one, a clean cut
on the one is never a mistake, and a long blend over one singer isn't either: DJs do both.
"""

import random
from dataclasses import dataclass, replace
from itertools import product

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.bars import COLUMNS, has_vocals, total_level
from downbeat.analysis.grid import BARS_PER_PHRASE
from downbeat.analysis.key import camelot_distance
from downbeat.features.clips import MIX_S
from downbeat.mixing.candidates import b_lead, bars_together
from downbeat.mixing.plan import BEATS_PER_BAR, Candidate, positions
from downbeat.mixing.rules import VOCAL_GENRES, drums_heard, energy_term, vocal_term
from downbeat.mixing.structure import SHORTEST_PHRASE, phrase_starts, section_starts
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import Tempo
from downbeat.render.effects import gain

CORRECT = "correct"
PHRASE_SHIFTS = (-3, -2, 2, 3)  # bars. 4 is half a phrase and can sound right, 1 may be our error
BEAT_SHIFTS = (0.25, 0.375, 0.5)
OFF_THE_ONE = (0.5, 1.0, 1.5)  # beats
SPEEDS = (0.04, 0.05, 0.06, 0.07)
MIN_DRIFT = 1.0  # beats that B must drift during the blend

MIN_VOCALS = 0.6  # score of B0's vocal term: at most one bar with two singers
MIN_ENERGY = 0.5  # score of B0's energy term: no jump or hole of more than 6 dB
KEY_SURE = 0.5  # with a lower key confidence we can't say what clashes
BASS_HEARD_DB = -10.0  # bass louder than this against the full mix
TWO_SINGERS_BARS = 2  # bars with both singers clearly heard
SILENT_DB = -50.0  # changes below this level are not heard
CLEAR_CHANGE_DB = 3.0  # in the five levels together, where a section starts


@dataclass(frozen=True)
class Mix:
    a: Analysis
    b: Analysis
    tempo: Tempo
    c: Candidate


@dataclass(frozen=True)
class Broken:
    c: Candidate
    shift_beats: float = 0.0  # B plays from this much later in the song
    speed: float = 1.0  # B's speed is wrong by this factor
    key_shift: int = 0  # semitones between the songs that weren't there before


def has_room(m: Mix) -> bool:
    """Both songs have music for the whole clip."""
    b_bars = m.c.length_bars * m.tempo.b_bars_per_bar
    return (
        m.c.exit_bar >= BARS_PER_PHRASE
        and m.c.exit_bar + m.c.length_bars <= len(m.a.bars)
        and m.c.entry_bar >= b_lead(m.c, m.tempo)
        and m.c.entry_bar + b_bars + BARS_PER_PHRASE <= len(m.b.bars)
    )


def is_clean(m: Mix) -> bool:
    """No two singers, no cut words, and no hole or jump in the level."""
    fade_in = slice(m.c.entry_bar - b_lead(m.c, m.tempo), m.c.entry_bar)
    if has_vocals(m.b.bar_levels)[fade_in].any():
        return False
    return (
        vocal_term(m.a, m.b, m.c, m.tempo)[0] >= MIN_VOCALS
        and energy_term(m.a, m.b, m.c, m.tempo)[0] >= MIN_ENERGY
    )


def half_clip(m: Mix) -> float:
    """Bars of A heard before and after the middle of the mix."""
    return MIX_S / 2 * m.a.bpm / 60 / BEATS_PER_BAR


def heard_sections(m: Mix) -> list[float]:
    """Where a section of B starts in the clip, in bars of A after its exit."""
    # B is loud enough from the middle of a blend on. The last bar is too late to notice.
    first, last = m.c.length_bars / 2, m.c.length_bars / 2 + half_clip(m) - 1
    starts = [(s - m.c.entry_bar) / m.tempo.b_bars_per_bar for s in section_starts(m.b)]
    return [s for s in starts if first <= s <= last]


def clear_start(track: Analysis, bar: int) -> bool:
    """The levels show that a section starts at this bar, and not up to 3 bars beside it.

    The section model is sometimes a few bars off. Then the good and the broken version would
    be the wrong way round.
    """
    levels = np.maximum(track.bar_levels, SILENT_DB)
    near = range(bar - 3, bar + 4)
    if near[0] < SHORTEST_PHRASE or near[-1] + SHORTEST_PHRASE > len(levels):
        return False
    before = [levels[i - SHORTEST_PHRASE : i].mean(axis=0) for i in near]
    after = [levels[i : i + SHORTEST_PHRASE].mean(axis=0) for i in near]
    change = np.linalg.norm(np.subtract(after, before), axis=1)
    return change[3] >= CLEAR_CHANGE_DB and change.argmax() == 3


def on_phrase(m: Mix) -> bool:
    """No section of B starts off A's count of four bars."""
    return all(s % SHORTEST_PHRASE == 0 for s in heard_sections(m))


def drums_meet(m: Mix) -> bool:
    """Drums are heard in both songs in at least half of the bars where they meet."""
    if m.c.length_bars:
        bars_a, bars_b = bars_together(m.c, m.tempo)
    else:  # the bar before the switch against the bar after it
        steps = np.arange(SHORTEST_PHRASE)
        bars_a, bars_b = m.c.exit_bar - 1 - steps, m.c.entry_bar + steps
    return (drums_heard(m.a, bars_a) & drums_heard(m.b, bars_b)).mean() >= 0.5


def bars_with_two_singers(m: Mix) -> float:
    """Bars of A in which both singers are clearly heard, with the EQ and faders."""
    steps = np.arange(0, m.c.length_bars, 0.5)
    steps = steps[np.abs(steps - m.c.length_bars / 2) < half_clip(m)]
    ramps = TECHNIQUES[m.c.technique].ramps(m.c.length_bars * BEATS_PER_BAR)
    both = np.ones(len(steps), bool)
    for deck, track, bars in (
        ("A", m.a, m.c.exit_bar + steps),
        ("B", m.b, m.c.entry_bar + steps * m.tempo.b_bars_per_bar),
    ):
        moves = [r for r in ramps if r.deck == deck]
        level = [
            gain(positions(moves, control, steps * BEATS_PER_BAR, 0.02))
            for control in ("volume", "mid")
        ]
        both &= has_vocals(track.bar_levels)[bars.astype(int)] & (level[0] * level[1] > 0.5)
    return both.sum() / 2


def b_beat(m: Mix) -> float:
    """Seconds between the beats in B, or A's beats if those are closer together."""
    return 60 / m.b.bpm * min(1, m.tempo.b_beats_per_beat)


def beat_shift(m: Mix, sizes: tuple[float, ...], rng: random.Random) -> float:
    shift = rng.choice(sizes) * rng.choice((-1, 1))
    first = m.b.bars[m.c.entry_bar - b_lead(m.c, m.tempo)]
    return shift if first + shift * b_beat(m) >= 0 else -shift  # B can't start before its audio


def phrase(m: Mix, rng: random.Random) -> Broken | None:
    if not on_phrase(m):
        return None
    for bars in rng.sample(PHRASE_SHIFTS, len(PHRASE_SHIFTS)):
        c = replace(m.c, entry_bar=m.c.entry_bar + bars)
        moved = replace(m, c=c)
        if not has_room(moved) or c.entry_bar in phrase_starts(m.b) or not is_clean(moved):
            continue
        sections = heard_sections(moved)
        # At half time 2 bars of B are 4 bars of A, which is on the count again. The basses are
        # swapped in the middle of a blend, so a section that starts there sounds right too.
        counts = (0, m.c.length_bars / 2)
        if not sections or any((s - c0) % SHORTEST_PHRASE == 0 for s in sections for c0 in counts):
            continue
        heard = {round(x.c.entry_bar + s * m.tempo.b_bars_per_bar)
                 for x in (m, moved) for s in heard_sections(x)}  # fmt: skip
        if all(clear_start(m.b, bar) for bar in heard):
            return Broken(c)
    return None


def beats(m: Mix, rng: random.Random) -> Broken | None:
    if not m.c.length_bars or not drums_meet(m):
        return None
    return Broken(m.c, shift_beats=beat_shift(m, BEAT_SHIFTS, rng))


def tempo(m: Mix, rng: random.Random) -> Broken | None:
    sizes = [s for s in SPEEDS if s * m.c.length_bars * BEATS_PER_BAR >= MIN_DRIFT]
    if not sizes or not drums_meet(m):
        return None
    # Towards B's own speed. Away from it, B would always be stretched more than in the good clip.
    direction = -1 if m.tempo.rate > 1 else 1
    return Broken(m.c, speed=1 + direction * rng.choice(sizes))


def key(m: Mix, rng: random.Random) -> Broken | None:
    distance = camelot_distance(m.a.camelot, m.b.camelot)
    sure = min(m.a.key_confidence, m.b.key_confidence) >= KEY_SURE
    if m.c.length_bars < BARS_PER_PHRASE or distance > 1 or not sure:
        return None
    return Broken(m.c, key_shift=rng.choice((-1, 1)))


def bass(m: Mix, rng: random.Random) -> Broken | None:
    if m.c.length_bars < 2 * BARS_PER_PHRASE:
        return None
    for track, bars in zip((m.a, m.b), bars_together(m.c, m.tempo), strict=True):
        levels = np.array(track.bar_levels)[bars]
        if np.mean(levels[:, COLUMNS.index("low")] - total_level(levels)) < BASS_HEARD_DB:
            return None
    return Broken(m.c)


def vocals(m: Mix, rng: random.Random) -> Broken | None:
    if not m.c.length_bars or not {m.a.genre_group, m.b.genre_group} & set(VOCAL_GENRES):
        return None
    if bars_with_two_singers(m):
        return None
    # The nearest other phrases where both sing. Everything else about the mix stays right.
    points = sorted(
        product(phrase_starts(m.a), phrase_starts(m.b)),
        key=lambda p: abs(p[0] - m.c.exit_bar) + abs(p[1] - m.c.entry_bar),
    )
    for exit_bar, entry_bar in points:
        moved = replace(m, c=replace(m.c, exit_bar=exit_bar, entry_bar=entry_bar))
        if (
            has_room(moved)
            and bars_with_two_singers(moved) >= TWO_SINGERS_BARS
            and energy_term(m.a, m.b, moved.c, m.tempo)[0] >= MIN_ENERGY
            and on_phrase(moved)
        ):
            return Broken(moved.c)
    return None


def downbeat(m: Mix, rng: random.Random) -> Broken | None:
    if m.c.length_bars or not drums_meet(m):
        return None
    return Broken(m.c, shift_beats=beat_shift(m, OFF_THE_ONE, rng))


MISTAKES = {f.__name__: f for f in (phrase, beats, tempo, key, bass, vocals, downbeat)}


def transposed(camelot: str, semitones: int) -> str:
    """One semitone up is seven steps up on the Camelot wheel."""
    return f"{(int(camelot[:-1]) - 1 + 7 * semitones) % 12 + 1}{camelot[-1]}"
