"""The full mix of a set, as one MP3.

Around every transition we render a window: 4 bars of A, the transition and 4 bars of B, with
the same code as the previews. Between two windows a song plays untouched. In a window B plays
at A's tempo, so after it B goes back to its own tempo in small steps, like a DJ who slowly
moves the pitch fader back.

The mix is made in pieces that go straight to ffmpeg. Only the two songs of the current
transition are in memory.
"""

from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.audio import SR, Audio, decode, stream_mp3
from downbeat.mixing import MixError, MixPlan
from downbeat.mixing.plan import BEATS_PER_BAR
from downbeat.mixing.sequence import WINDOW_BARS
from downbeat.render.effects import change_tempo, limit_pieces
from downbeat.render.transition import (
    MARGIN_S,
    cut_out,
    loudness_gain,
    mix_decks,
    window_end,
    window_start,
)

RETURN_BARS = 16  # at most this long to get back to a song's own tempo, one step per bar
PIECE = 10 * SR  # untouched audio goes to ffmpeg in pieces of 10 s
EDGE = round(0.005 * SR)  # 5 ms fades at the very start and end of the mix, against clicks

# How two parts at different tempos are joined. Measured on tones and drums: without the search
# a tone can drop by 6 dB at a join, with it by less than 0.1 dB.
JOIN_FADE = round(0.01 * SR)
JOIN_SEARCH = round(0.005 * SR)  # too short to hear as a beat that is early or late
JOIN_BEFORE = round(0.01 * SR)  # the fade ends this long before the beat, so it stays sharp


def write_full_mix(
    tracks: list[Analysis], plans: list[MixPlan], path: Path
) -> tuple[list[float], float]:
    """Writes the MP3. Returns when each song is first heard and how long the mix is, in s."""
    check_plans(tracks, plans)
    starts = []
    length = stream_mp3(limit_pieces(full_mix(tracks, plans, starts), SR), SR, path)
    return starts, length / SR


def check_plans(tracks: list[Analysis], plans: list[MixPlan]) -> None:
    """Refuse plans that don't belong to these analyses or leave a song no time alone."""
    for (a, b), plan in zip(pairwise(tracks), plans, strict=True):
        b_bars = plan.length_bars * plan.b_beats_per_beat
        fits_a = plan.exit_bar < len(a.bars) and plan.exit_bar + plan.length_bars <= len(a.bars)
        fits_b = plan.entry_bar + b_bars < len(b.bars)
        for track, fits in ((a, fits_a), (b, fits_b)):
            if not fits:
                raise MixError(f"{track.file}: analysed again since its mixes were made")
    for i, (before, after) in enumerate(pairwise(plans), 1):
        song = tracks[i]
        first = window_end(tracks[i - 1], song, before, SR, WINDOW_BARS)
        # has_room counts bars. In a song that drifts they can be shorter than its BPM says.
        alone = window_start(song, after, SR, WINDOW_BARS) - first
        if alone < BEATS_PER_BAR * 60 / song.bpm * SR:
            raise MixError(f"{song.file}: no room between the mix into it and the mix out of it")


def full_mix(
    tracks: list[Analysis], plans: list[MixPlan], starts: list[float]
) -> Iterator[np.ndarray]:
    """The mix in pieces, before the limiter. Adds the second each song starts to `starts`."""
    song = decode(tracks[0].file)
    position = 0  # sample of the song from where it plays alone
    length = 0  # samples of the mix so far
    starts.append(0.0)
    for i, plan in enumerate(plans):
        a, b = tracks[i], tracks[i + 1]
        stop = window_start(a, plan, SR, WINDOW_BARS)
        yield from play_alone(song, position, stop, loudness_gain(a))
        length += stop - position

        next_song = decode(b.file)
        window, zero = mix_decks(song, next_song, a, b, plan, WINDOW_BARS)
        starts.append((length + zero) / SR + first_heard(plan) * 60 / a.bpm)
        position = window_end(a, b, plan, SR, WINDOW_BARS)
        song = next_song
        over = position - len(song.samples)
        if over > 0:  # a short last song can end inside the window
            window = window[: len(window) - round(over / plan.b_rate)]
            window[-EDGE:] *= np.linspace(1, 0, EDGE)[:, None]
        elif plan.b_rate != 1:
            # The window ends on a bar line of B, and so does the last bar before the next one.
            bar = plan.entry_bar + round((plan.length_bars + WINDOW_BARS) * plan.b_beats_per_beat)
            is_last = i == len(plans) - 1
            last_bar = len(b.bars) - 1 if is_last else plans[i + 1].exit_bar - WINDOW_BARS
            lines = [position, *(round(t * SR) for t in b.bars[bar + 1 : last_bar])]
            split = len(window) - round(MARGIN_S * SR)
            yield window[:split]
            length += split
            window, position = return_to_own_tempo(
                window[split:], song, lines[: RETURN_BARS + 1], plan.b_rate, loudness_gain(b)
            )
        yield window
        length += len(window)
    yield from play_alone(song, position, len(song.samples), loudness_gain(tracks[-1]))


def first_heard(plan: MixPlan) -> float:
    """The beat on which B's fader starts to go up. Beat 0 is B's entry bar."""
    moves = [r.start for r in plan.ramps if (r.deck, r.control) == ("B", "volume")]
    return max(min(moves, default=0), -plan.lead_beats)


def play_alone(song: Audio, first: int, stop: int, gain: float) -> Iterator[np.ndarray]:
    """The song from sample `first` to `stop`, only louder or softer."""
    for start in range(first, stop, PIECE):
        yield cut_song(song, start, min(PIECE, stop - start)) * gain


def cut_song(song: Audio, first: int, n: int) -> np.ndarray:
    """n samples of the song, with a short fade at its very start and end."""
    end = len(song.samples)
    edges = np.interp(np.arange(first, first + n), [0, EDGE, end - EDGE, end], [0, 1, 1, 0])
    return cut_out(song.samples, first, n) * edges[:, None]


def return_to_own_tempo(
    mix: np.ndarray, song: Audio, lines: list[int], rate: float, gain: float
) -> tuple[np.ndarray, int]:
    """Continue `mix`, which ends at the bar line lines[0] of the song, with a new tempo per bar.

    `lines` are samples of the song. From the last one on it has its own tempo. Returns the
    audio and the sample of the song that comes next.
    """
    margin = round(MARGIN_S * SR)
    steps = len(lines) - 1
    # A little at its own tempo for the last join, but not past the end of the song.
    stop = min(lines[-1] + margin, len(song.samples))
    for n, (first, last) in enumerate(pairwise([*lines, stop]), 1):
        step_rate = rate + (1 - rate) * n / (steps + 1)
        part = cut_song(song, first - margin, last - first + 2 * margin)
        if n <= steps:
            part = change_tempo(part, SR, step_rate)
        else:
            step_rate = 1
        line = round(margin / step_rate)
        end = line + round((last - first) / step_rate)
        mix = join(mix, part[:end] * gain, line)
    return mix, stop


def join(before: np.ndarray, after: np.ndarray, line: int) -> np.ndarray:
    """Fade from `before` into `after` just ahead of a beat.

    That beat is the end of `before` and sample `line` of `after`. A changed tempo moves the
    waves a little, and two waves against each other cancel out. So `after` may start up to
    5 ms earlier or later, wherever the two are most alike.
    """
    stop = len(before) - JOIN_BEFORE
    old = before[stop - JOIN_FADE : stop]
    start = line - JOIN_BEFORE - JOIN_FADE

    def difference(shift: int) -> tuple[float, int]:
        new = after[start + shift : start + shift + JOIN_FADE]
        return np.square(new - old).sum(), abs(shift)  # in silence: don't move

    start += min(range(-JOIN_SEARCH, JOIN_SEARCH + 1), key=difference)
    fade = np.linspace(0, 1, JOIN_FADE)[:, None]
    both = old * (1 - fade) + after[start : start + JOIN_FADE] * fade
    return np.concatenate([before[: stop - JOIN_FADE], both, after[start + JOIN_FADE :]])
