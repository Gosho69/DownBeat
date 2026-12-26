"""Decode any audio file to 44.1 kHz stereo with ffmpeg, read its tags, and write MP3s.

Everything goes through this one decoder. Different MP3 decoders start the audio a few
milliseconds apart, so using one decoder everywhere keeps beat times consistent between
analysis, rendering and training.
"""

import json
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 44100
MAX_SECONDS = 15 * 60
MAX_BYTES = 50 * 1024 * 1024
TIMEOUT_S = 120
# Real audio containers only. Playlist formats (m3u8, ffconcat) can point to other files.
FORMATS = "aac,aiff,flac,matroska,mov,mp3,ogg,w64,wav"


MAX_TAG_LENGTH = 200  # like the columns in the database
NO_ARTIST = {"unknown artist", "various artists"}  # what CD rippers write when they don't know


class AudioError(ValueError):
    """The file cannot be used: not audio, too long, too big, or no beats found."""


@dataclass
class Audio:
    samples: np.ndarray  # shape (n, 2), float32, about -1..1 (loud MP3s go over)
    sr: int

    @property
    def mono(self) -> np.ndarray:
        return self.samples.mean(axis=1)

    @property
    def duration(self) -> float:
        return len(self.samples) / self.sr


@dataclass
class Tags:
    """What the file says about itself. None if it says nothing that we can use."""

    title: str | None = None
    artist: str | None = None
    isrc: str | None = None  # the number of the recording, the same in every shop


def read_tags(path: Path | str) -> Tags:
    """Never fails: a song with broken tags is still a good song."""
    try:
        # The same limits as in decode().
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", FORMATS,
             "-select_streams", "a",  # not the cover, a picture can have a title too
             "-show_entries", "format_tags:stream_tags", "-of", "json", str(Path(path).resolve())],
            capture_output=True, timeout=TIMEOUT_S, start_new_session=True,
        )  # fmt: skip
        found = json.loads(result.stdout.decode(errors="replace"))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return Tags()
    # Most formats have the tags on the file, Ogg on the audio stream. ISRC is TSRC in an MP3.
    tags = {}
    for part in [found.get("format", {}), *found.get("streams", [])]:
        for name, value in part.get("tags", {}).items():
            tags.setdefault(name.lower(), value)
    artist = clean_tag(tags.get("artist"))
    if artist and artist.lower() in NO_ARTIST:
        artist = None
    isrc = clean_isrc(tags.get("isrc")) or clean_isrc(tags.get("tsrc"))
    return Tags(clean_tag(tags.get("title")), artist, isrc)


def clean_tag(text: str | None) -> str | None:
    """One line that fits in the database, or None if there is nothing to see."""
    text = fix_cyrillic(text or "")
    text = "".join(c if c.isprintable() else " " for c in text)  # NUL, line breaks, ...
    text = " ".join(text.split())[:MAX_TAG_LENGTH].strip()
    return None if "\ufffd" in text else text or None  # \ufffd: letters that can't be read


def fix_cyrillic(text: str) -> str:
    """Old Bulgarian files have Cyrillic tags (cp1251) that are marked as Western (latin-1), so
    "Графа" is read as "Ãðàôà". No Western word has three letters with accents in a row."""
    if not re.search("[À-ÿ]{3}", text):
        return text
    try:
        return text.encode("latin-1").decode("cp1251")
    except UnicodeError:  # other letters too, so it was something else
        return text


def clean_isrc(text: str | None) -> str | None:
    """USRC17607839 for "us-rc1-76-07839", or None if it is not an ISRC."""
    isrc = re.sub(r"[\s-]", "", text or "").upper()
    return isrc if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", isrc) else None


def decode(path: Path | str) -> Audio:
    # An absolute path, because ffmpeg reads "-x.mp3" as an option and "a:b.mp3" as a URL.
    path = Path(path).resolve()
    if not path.is_file():
        raise AudioError(f"file not found: {path}")
    if path.stat().st_size > MAX_BYTES:
        raise AudioError(f"file is larger than {MAX_BYTES // 2**20} MB: {path.name}")

    # Raw 32-bit float samples, two interleaved channels, straight into memory. The length
    # in the file header can be wrong, so ffmpeg stops just after the limit (-t) and we
    # check the length we really got. -t believes the timestamps in the file, and a small file
    # with false ones can grow to many GB, so -fs also limits the bytes. In its own session ffmpeg
    # doesn't get the Ctrl+C that stops the worker, so the worker can finish the track first.
    limit_s = MAX_SECONDS + 1
    try:
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error",
             "-protocol_whitelist", "file", "-format_whitelist", FORMATS, "-i", str(path),
             "-t", str(limit_s), "-fs", str(limit_s * SR * 8),
             "-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
            capture_output=True, timeout=TIMEOUT_S, start_new_session=True,
        )  # fmt: skip
    except FileNotFoundError:
        raise RuntimeError("ffmpeg is not installed (brew install ffmpeg)") from None
    except subprocess.TimeoutExpired:
        raise AudioError(f"decoding took longer than {TIMEOUT_S} s: {path.name}") from None
    if result.returncode != 0 or not result.stdout:
        raise AudioError(f"not an audio file: {path.name}")
    samples = np.frombuffer(result.stdout, dtype=np.float32).reshape(-1, 2)
    if len(samples) > MAX_SECONDS * SR:
        raise AudioError(f"track is longer than {MAX_SECONDS // 60} min: {path.name}")
    audio = Audio(samples=samples, sr=SR)
    # A damaged file can hold samples that aren't numbers, or so large that their mean isn't one.
    # The key detection hangs on them.
    if not np.isfinite(audio.mono).all():
        raise AudioError(f"the sound is damaged: {path.name}")
    return audio


def write_mp3(samples: np.ndarray, sr: int, path: Path, bitrate: str = "192k") -> None:
    channels = 1 if samples.ndim == 1 else samples.shape[1]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.mp3")  # rename at the end, so there is never half a file
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr),
         "-ac", str(channels), "-i", "pipe:0", "-b:a", bitrate, str(tmp)],
        input=samples.astype(np.float32).tobytes(), check=True, start_new_session=True,
    )  # fmt: skip
    tmp.replace(path)


def stream_mp3(pieces: Iterable[np.ndarray], sr: int, path: Path, bitrate: str = "192k") -> int:
    """Like write_mp3, for stereo that is made piece by piece. Returns the number of samples."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.mp3")
    length = 0
    try:
        # If a piece can't be made, `with` closes the pipe and waits until ffmpeg has stopped.
        with subprocess.Popen(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr),
             "-ac", "2", "-i", "pipe:0", "-b:a", bitrate, str(tmp)],
            stdin=subprocess.PIPE, start_new_session=True,
        ) as ffmpeg:  # fmt: skip
            for piece in pieces:
                ffmpeg.stdin.write(piece.astype(np.float32).tobytes())
                length += len(piece)
        if ffmpeg.returncode != 0:
            raise RuntimeError(f"ffmpeg could not write {path.name}")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)  # only still there if something failed
    return length
