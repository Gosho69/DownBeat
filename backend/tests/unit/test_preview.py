import numpy as np
import pytest

from downbeat.analysis.audio import decode
from downbeat.analysis.preview import PREVIEW_S, preview_start, write_preview
from downbeat.analysis.sections import Section

SR = 44100
BARS = np.arange(0, 120, 2.0)
QUIET = np.full((len(BARS), 5), -40.0)


def section(label, start, end):
    first = int(start / 2)
    return Section(label, float(start), float(end), first, int(end / 2) - first)


def test_starts_at_the_first_chorus():
    sections = [section("intro", 0, 32), section("chorus", 32, 64), section("chorus", 80, 120)]
    assert preview_start(sections, QUIET, BARS, 120.0) == 32


def test_without_a_chorus_it_starts_at_the_loudest_phrase():
    levels = QUIET.copy()
    levels[0:8] = -10  # a loud start is skipped: it lies in the first quarter
    levels[24:32] = -20
    assert preview_start([section("verse", 0, 120)], levels, BARS, 120.0) == 48


def test_a_late_chorus_still_leaves_30_seconds():
    assert preview_start([section("chorus", 100, 120)], QUIET, BARS, 121.0) == 90


def test_a_short_track_starts_at_the_beginning():
    assert preview_start([section("chorus", 10, 20)], QUIET[:10], BARS[:10], 20.0) == 0


def test_the_file_is_30_seconds_with_a_fade(tmp_path):
    t = np.arange(60 * SR) / SR
    wave = (0.9 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    path = tmp_path / "a" / "preview.mp3"
    write_preview(np.stack([wave, wave], axis=1), SR, 10.0, -20.0, path)
    clip = decode(path)
    assert clip.duration == pytest.approx(PREVIEW_S, abs=0.1)
    level = np.abs(clip.samples)
    assert level[: SR // 50].max() < 0.1
    assert 0.9 < level[SR : 2 * SR].max() <= 1.05  # turned up, but not clipped
    assert [p.name for p in path.parent.iterdir()] == ["preview.mp3"]


def test_a_first_bar_just_before_the_audio_starts_at_the_beginning(tmp_path):
    bars = np.arange(17) * 2.0 - 0.003  # the fitted grid can start a few ms before the file
    start = preview_start([section("verse", 0, 34)], QUIET[:17], bars, 34.0)
    assert start < 0
    path = tmp_path / "preview.mp3"
    write_preview(np.full((34 * SR, 2), 0.1, np.float32), SR, start, None, path)
    assert decode(path).duration == pytest.approx(PREVIEW_S, abs=0.1)
