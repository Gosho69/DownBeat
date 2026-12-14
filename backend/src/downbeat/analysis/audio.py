"""Decode any audio file to 44.1 kHz stereo with ffmpeg.

Everything goes through this one decoder. Different MP3 decoders start the audio a few
milliseconds apart, so using one decoder everywhere keeps beat times consistent between
analysis, rendering and training.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 44100
MAX_SECONDS = 15 * 60
MAX_BYTES = 50 * 1024 * 1024


class AudioError(ValueError):
    """The file cannot be used: not audio, too long, too big, or no beats found."""


@dataclass
class Audio:
    samples: np.ndarray  # shape (n, 2), float32, -1..1
    sr: int

    @property
    def mono(self) -> np.ndarray:
        return self.samples.mean(axis=1)

    @property
    def duration(self) -> float:
        return len(self.samples) / self.sr


def probe_duration(path: Path) -> float:
    """Length of the first audio stream in seconds. Raises AudioError if there is none."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
         "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )  # fmt: skip
    try:
        return float(result.stdout.strip())
    except ValueError:
        raise AudioError(f"not an audio file: {path.name}") from None


def decode(path: Path | str) -> Audio:
    path = Path(path)
    if not path.is_file():
        raise AudioError(f"file not found: {path}")
    if path.stat().st_size > MAX_BYTES:
        raise AudioError(f"file is larger than {MAX_BYTES // 2**20} MB: {path.name}")
    duration = probe_duration(path)
    if duration > MAX_SECONDS:
        raise AudioError(f"track is longer than {MAX_SECONDS // 60} min: {path.name}")

    # Raw 32-bit float samples, two interleaved channels, straight into memory.
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-f", "f32le", "-ac", "2",
         "-ar", str(SR), "-"],
        capture_output=True,
    )  # fmt: skip
    if result.returncode != 0 or not result.stdout:
        raise AudioError(f"ffmpeg could not decode {path.name}")
    samples = np.frombuffer(result.stdout, dtype=np.float32).reshape(-1, 2)
    return Audio(samples=samples, sr=SR)
