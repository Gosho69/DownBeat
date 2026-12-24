"""Track analysis: decode, beats, grid, key, loudness, stems, sections and levels per bar.

    analysis = analyse("track.mp3", genre_group="edm")
    save(analysis, Path("data/analysis/track.json"))

The result is one JSON file per track. ANALYSIS_VERSION goes up whenever the output changes,
so old files can be found and analysed again.
"""

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from downbeat.analysis.audio import AudioError, decode
from downbeat.analysis.bars import measure_bars
from downbeat.analysis.beats import default_device, track_beats
from downbeat.analysis.grid import fit_grid
from downbeat.analysis.key import detect_key
from downbeat.analysis.loudness import measure_loudness
from downbeat.analysis.preview import preview_start
from downbeat.analysis.sections import Section, find_sections
from downbeat.analysis.stems import separate
from downbeat.analysis.timbre import measure_timbre

ANALYSIS_VERSION = 3
MIN_AGREEMENT = 0.7  # below this the bar starts are a guess (3/4 time, unclear downbeats)


@dataclass
class Analysis:
    file: str
    duration_s: float
    genre_group: str | None
    bpm: float
    offset_s: float
    steady_tempo: bool
    grid_error_ms: float
    octave_fix: str
    downbeat_agreement: float
    key: str
    camelot: str
    key_confidence: float
    lufs: float | None
    peak_db: float | None
    beats: list[float]
    downbeats: list[float]  # as tracked, before the grid
    bars: list[float]
    phrases: list[float]
    sections: list[Section] = field(default_factory=list)
    bar_levels: list[list[float]] = field(default_factory=list)  # per bar, see bars.COLUMNS
    timbre: list[float] = field(default_factory=list)  # see timbre.py
    preview_start_s: float = 0.0
    timings_s: dict[str, float] = field(default_factory=dict)
    analysis_version: int = ANALYSIS_VERSION

    def summary(self) -> str:
        tempo = "" if self.steady_tempo else " (tempo drifts)"
        bars = "" if self.downbeat_agreement >= MIN_AGREEMENT else " (bars uncertain)"
        loud = f"{self.lufs:.1f} LUFS" if self.lufs is not None else "silent"
        return (
            f"{Path(self.file).name}: {self.bpm:.2f} BPM{tempo}, {self.camelot} ({self.key}), "
            f"{loud}, {len(self.bars)} bars{bars}, {len(self.sections)} sections"
        )


def analyse(
    path: Path | str, genre_group: str | None = None, device: str | None = None
) -> Analysis:
    timings: dict[str, float] = {}

    def timed(name, fn, *args, **kwargs):
        start = time.perf_counter()
        result = fn(*args, **kwargs)
        timings[name] = round(time.perf_counter() - start, 2)
        return result

    device = device or default_device()
    audio = timed("decode", decode, path)
    mono = audio.mono
    found = timed("beats", track_beats, mono, audio.sr, genre_group, device)
    try:
        grid = timed("grid", fit_grid, found.beats, found.downbeats, audio.duration)
    except ValueError as e:
        raise AudioError(f"{Path(path).name}: {e}") from None
    key = timed("key", detect_key, mono, audio.sr)
    loudness = timed("loudness", measure_loudness, audio.samples, audio.sr)
    stems = timed("stems", separate, audio.samples, audio.sr, device)
    sections = timed("sections", find_sections, stems, audio.sr, grid.bars, audio.duration)
    levels = timed("bars", measure_bars, audio.samples, stems, audio.sr, grid.bars, loudness.lufs)
    timbre = timed("timbre", measure_timbre, mono, audio.sr)
    for s in sections:
        s.start_s, s.end_s = round(s.start_s, 3), round(s.end_s, 3)

    def ms(times) -> list[float]:
        return [round(float(t), 3) for t in times]

    return Analysis(
        file=str(path),
        duration_s=round(audio.duration, 3),
        genre_group=genre_group,
        bpm=round(grid.bpm, 3),
        offset_s=round(grid.offset_s, 4),
        steady_tempo=grid.steady,
        grid_error_ms=round(grid.error_ms, 1),
        octave_fix=found.octave_fix,
        downbeat_agreement=round(grid.downbeat_agreement, 3),
        key=key.key,
        camelot=key.camelot,
        key_confidence=round(key.confidence, 3),
        lufs=None if loudness.lufs is None else round(loudness.lufs, 2),
        peak_db=None if loudness.peak_db is None else round(loudness.peak_db, 2),
        beats=ms(grid.beats),
        downbeats=ms(found.downbeats),
        bars=ms(grid.bars),
        phrases=ms(grid.phrases),
        sections=sections,
        bar_levels=[[round(float(v), 1) for v in row] for row in levels],
        timbre=[round(float(v), 2) for v in timbre],
        preview_start_s=round(preview_start(sections, levels, grid.bars, audio.duration), 3),
        timings_s=timings,
    )


def save(analysis: Analysis, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write next to the target and rename, so a stopped run never leaves half a file.
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")  # one per process
    tmp.write_text(json.dumps(asdict(analysis), indent=1))
    tmp.replace(path)


def load(path: Path) -> Analysis:
    data = json.loads(path.read_text())
    data["sections"] = [Section(**s) for s in data.get("sections", [])]
    return Analysis(**data)
