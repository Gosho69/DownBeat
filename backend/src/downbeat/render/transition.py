"""Renders one transition: some bars of A alone, the mix, then some bars of B alone."""

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.audio import Audio
from downbeat.analysis.bars import TARGET_LUFS
from downbeat.mixing.plan import BEATS_PER_BAR, START, MixPlan, Ramp
from downbeat.render.effects import change_tempo, echo_tail, eq, gain, high_pass, limit

BARS_AROUND = 8  # bars of A before the mix and of B after it
FLICK_S = 0.01  # a sudden move takes 10 ms and ends exactly on its beat, so it doesn't click
MARGIN_S = 0.5  # extra audio around the part of B we stretch
FADE_IN_S, FADE_OUT_S = 0.05, 2.0  # of the whole clip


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


def cut_out(samples: np.ndarray, first: int, n: int) -> np.ndarray:
    """n samples from position `first`, with silence where the track has no audio."""
    out = np.zeros((n, 2))
    begin, end = max(first, 0), min(first + n, len(samples))
    if end > begin:
        out[begin - first : end - first] = samples[begin:end]
    return out


def loudness_gain(track: Analysis) -> float:
    return 10 ** ((TARGET_LUFS - track.lufs) / 20) if track.lufs is not None else 1.0


def play_deck(
    audio: np.ndarray, sr: int, ramps: list[Ramp], beats: np.ndarray, flick: float
) -> tuple[np.ndarray, np.ndarray]:
    """The deck's sound after the EQ and filter, and its fader gain at every sample."""
    low, mid, high, knob, fader = (
        positions(ramps, control, beats, flick)
        for control in ("low", "mid", "high", "filter", "volume")
    )
    return high_pass(eq(audio, sr, low, mid, high), sr, knob), gain(fader)[:, None]


def render_transition(
    audio_a: Audio, audio_b: Audio, a: Analysis, b: Analysis, plan: MixPlan
) -> np.ndarray:
    sr = audio_a.sr
    beat = 60 / a.bpm * sr  # samples per beat, at A's tempo
    flick = FLICK_S * sr / beat

    # `zero` is the sample of the clip where B's first beat lands.
    exit_sample = round(a.bars[plan.exit_bar] * sr)
    zero = min(exit_sample, round(BARS_AROUND * BEATS_PER_BAR * beat))
    after = round((plan.length_bars + BARS_AROUND) * BEATS_PER_BAR * beat)
    n = zero + after
    beats = (np.arange(n) - zero) / beat

    deck_a = cut_out(audio_a.samples, exit_sample - zero, n) * loudness_gain(a)
    ramps_a = [r for r in plan.ramps if r.deck == "A"]
    sound, fader = play_deck(deck_a, sr, ramps_a, beats, flick)
    mix = sound * fader
    if any(r.control == "echo" for r in ramps_a):
        # The echo comes after the fader, so it rings on when the fader goes down.
        tail = echo_tail(sound[zero - round(beat) : zero], sr)[:after]
        mix[zero : zero + len(tail)] += tail

    # Stretch only the part of B we need, starting a little before the entry point.
    margin = round(MARGIN_S * sr)
    entry_sample = round(b.bars[plan.entry_bar] * sr)
    needed = round(after * plan.b_rate) + 2 * margin
    part = cut_out(audio_b.samples, entry_sample - margin, needed)
    if plan.b_rate != 1:
        part = change_tempo(part, sr, plan.b_rate)
    # B fades in over the 10 ms before its first beat.
    lead = min(zero, round(FLICK_S * sr))
    deck_b = np.zeros((n, 2))
    deck_b[zero - lead :] = cut_out(part, round(margin / plan.b_rate) - lead, after + lead)
    deck_b[zero - lead : zero] *= np.linspace(0, 1, lead)[:, None]
    ramps_b = [r for r in plan.ramps if r.deck == "B"]
    sound, fader = play_deck(deck_b * loudness_gain(b), sr, ramps_b, beats, flick)
    mix += sound * fader

    mix = limit(mix, sr)
    edges = [0, FADE_IN_S * sr, n - FADE_OUT_S * sr, n]
    return mix * np.interp(np.arange(n), edges, [0, 1, 1, 0])[:, None]
