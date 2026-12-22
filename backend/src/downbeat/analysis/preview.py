"""A 30 second MP3 preview for the swipe app, starting at the first chorus."""

import subprocess
from pathlib import Path

import numpy as np

from downbeat.analysis.bars import TARGET_LUFS
from downbeat.analysis.grid import BARS_PER_PHRASE
from downbeat.analysis.sections import Section

PREVIEW_S = 30.0
FADE_S = 0.5


def preview_start(
    sections: list[Section], levels: np.ndarray, bars: np.ndarray, duration: float
) -> float:
    """Start of the first chorus, else of the loudest phrase after the first quarter."""
    latest = duration - PREVIEW_S
    if latest <= bars[0]:
        return 0.0
    choruses = [s.start_s for s in sections if s.label == "chorus"]
    if choruses:
        start = choruses[0]
    else:
        power = (10 ** (np.asarray(levels)[:, :3] / 10)).sum(axis=1)  # low + mid + high
        phrases = range(0, len(bars), BARS_PER_PHRASE)
        late = [i for i in phrases if duration / 4 <= bars[i] <= latest] or [0]
        start = bars[max(late, key=lambda i: power[i : i + BARS_PER_PHRASE].mean())]
    # A chorus near the end would give a short clip: use the last bar that leaves 30 s.
    return float(start if start <= latest else bars[bars <= latest][-1])


def write_preview(
    samples: np.ndarray, sr: int, start_s: float, lufs: float | None, path: Path
) -> None:
    first = int(round(start_s * sr))
    clip = samples[first : first + int(PREVIEW_S * sr)].copy()

    fade = np.linspace(0, 1, min(int(FADE_S * sr), len(clip) // 2))[:, None]
    clip[: len(fade)] *= fade
    clip[len(clip) - len(fade) :] *= fade[::-1]

    # Turn to -14 LUFS, but never so far that the loudest sample clips.
    gain = 10 ** ((TARGET_LUFS - lufs) / 20) if lufs is not None else 1.0
    clip *= min(gain, 0.99 / max(float(np.abs(clip).max(initial=0)), 1e-9))

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.mp3")  # rename at the end, so there is never half a file
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2",
         "-i", "pipe:0", "-b:a", "128k", str(tmp)],
        input=clip.astype(np.float32).tobytes(), check=True,
    )  # fmt: skip
    tmp.replace(path)
