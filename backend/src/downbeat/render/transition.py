"""Renders one transition: some bars of A alone, the mix, then some bars of B alone.

render_transition makes the preview of one mix. mix_decks is the same without the limiter and
the fades at the ends, so full_mix.py can join it to the rest of the songs.
"""

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.audio import Audio
from downbeat.analysis.bars import TARGET_LUFS
from downbeat.mixing.plan import BEATS_PER_BAR, MixPlan, Ramp, gain, positions
from downbeat.render.effects import change_tempo, echo_tail, eq, high_pass, limit

BARS_AROUND = 8  # bars of A before the mix and of B after it
FLICK_S = 0.01  # a sudden move takes 10 ms and ends exactly on its beat, so it doesn't click
MARGIN_S = 0.5  # extra audio around the part of B we stretch
FADE_IN_S, FADE_OUT_S = 0.05, 2.0  # of the whole clip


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


def window_start(a: Analysis, plan: MixPlan, sr: int, bars_around: int) -> int:
    """The sample of A where the rendered window starts."""
    before = round(bars_around * BEATS_PER_BAR * 60 / a.bpm * sr)
    return max(round(a.bars[plan.exit_bar] * sr) - before, 0)


def window_end(a: Analysis, b: Analysis, plan: MixPlan, sr: int, bars_around: int) -> int:
    """The sample of B that comes right after the rendered window."""
    after = round((plan.length_bars + bars_around) * BEATS_PER_BAR * 60 / a.bpm * sr)
    return round(b.bars[plan.entry_bar] * sr) + round(after * plan.b_rate)


def mix_decks(
    audio_a: Audio, audio_b: Audio, a: Analysis, b: Analysis, plan: MixPlan, bars_around: int
) -> tuple[np.ndarray, int]:
    """Both decks added up, before the limiter, and the sample where B's entry bar lands."""
    sr = audio_a.sr
    beat = 60 / a.bpm * sr  # samples per beat, at A's tempo
    flick = FLICK_S * sr / beat

    # `zero` is the sample of the clip where B's entry bar lands on A's exit bar.
    exit_sample = round(a.bars[plan.exit_bar] * sr)
    zero = exit_sample - window_start(a, plan, sr, bars_around)
    after = round((plan.length_bars + bars_around) * BEATS_PER_BAR * beat)
    n = zero + after
    beats = (np.arange(n) - zero) / beat

    deck_a = cut_out(audio_a.samples, exit_sample - zero, n) * loudness_gain(a)
    ramps_a = [r for r in plan.ramps if r.deck == "A"]
    sound, fader = play_deck(deck_a, sr, ramps_a, beats, flick)
    mix = sound * fader
    if any(r.control == "echo" for r in ramps_a):
        # The echo comes after the fader, so it rings on when the fader goes down.
        # Repeats at B's tempo, so the echo fits the song that comes in.
        one_beat = round(beat if plan.beats_match else 60 / b.bpm * sr)
        tail = echo_tail(sound[zero - one_beat : zero], sr)
        tail = tail[: after // one_beat * one_beat]  # only whole repeats, they end softly
        mix[zero : zero + len(tail)] += tail

    # Stretch only the part of B we need, starting a little before the entry point.
    margin = round(MARGIN_S * sr)
    entry_sample = round(b.bars[plan.entry_bar] * sr)
    lead = round(plan.lead_beats * beat)  # B already plays this long before `zero`
    needed = round((lead + after) * plan.b_rate) + 2 * margin
    part = cut_out(audio_b.samples, entry_sample - round(lead * plan.b_rate) - margin, needed)
    if plan.b_rate != 1:
        part = change_tempo(part, sr, plan.b_rate)
    # B fades in over the 10 ms before its first beat.
    start = max(zero - lead, 0)
    fade = min(start, round(FLICK_S * sr))
    deck_b = np.zeros((n, 2))
    skip = round(margin / plan.b_rate) + lead - zero  # sample of `part` at the clip's start
    deck_b[start - fade :] = cut_out(part, skip + start - fade, n - start + fade)
    deck_b[start - fade : start] *= np.linspace(0, 1, fade)[:, None]
    ramps_b = [r for r in plan.ramps if r.deck == "B"]
    sound, fader = play_deck(deck_b * loudness_gain(b), sr, ramps_b, beats, flick)
    mix += sound * fader
    return mix, zero


def render_transition(
    audio_a: Audio, audio_b: Audio, a: Analysis, b: Analysis, plan: MixPlan
) -> np.ndarray:
    sr = audio_a.sr
    mix, _ = mix_decks(audio_a, audio_b, a, b, plan, BARS_AROUND)
    mix = limit(mix, sr)
    n = len(mix)
    edges = [0, FADE_IN_S * sr, n - FADE_OUT_S * sr, n]
    return mix * np.interp(np.arange(n), edges, [0, 1, 1, 0])[:, None]
