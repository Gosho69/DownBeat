import numpy as np
import pytest

from downbeat.analysis import sections
from downbeat.analysis.sections import snap_to_bars

BARS = np.arange(0, 60, 2.0)  # 120 BPM: a bar every 2 s
DURATION = 60.5


def starts(found):
    return [s.start_s for s in found]


def assert_no_gaps(found):
    assert found[0].start_s == 0
    assert found[-1].end_s == DURATION
    for a, b in zip(found, found[1:], strict=False):
        assert a.end_s == b.start_s
        assert a.first_bar + a.n_bars == b.first_bar
    assert sum(s.n_bars for s in found) == len(BARS)


def test_boundaries_move_to_the_nearest_bar():
    found = snap_to_bars(
        [(0, 7.9, "intro"), (7.9, 16.2, "verse"), (16.2, 60.5, "chorus")], BARS, DURATION
    )
    assert starts(found) == [0, 8, 16]
    assert [s.first_bar for s in found] == [0, 4, 8]
    assert_no_gaps(found)


def test_a_section_with_no_bars_left_is_dropped():
    found = snap_to_bars(
        [(0, 7.8, "intro"), (7.8, 8.3, "break"), (8.3, 60.5, "chorus")], BARS, DURATION
    )
    assert [s.label for s in found] == ["intro", "chorus"]
    assert_no_gaps(found)


def test_start_and_end_labels_join_their_neighbours():
    found = snap_to_bars(
        [(0, 0.4, "start"), (0.4, 20, "inst"), (20, 58, "outro"), (58, 60.5, "end")],
        BARS,
        DURATION,
    )
    assert [s.label for s in found] == ["instrumental", "outro"]
    assert_no_gaps(found)


def test_first_section_starts_with_the_track_even_if_the_first_bar_is_later():
    found = snap_to_bars([(0, 20, "intro"), (20, 60.5, "verse")], BARS + 1, DURATION)
    assert starts(found) == [0, 19]
    assert_no_gaps(found)


def test_only_silence_gives_no_sections():
    assert snap_to_bars([(0, 60.5, "end")], BARS, DURATION) == []


def test_an_untrained_model_runs_on_four_stems(monkeypatch):
    """Checks that the stems reach the model in the right form (no download)."""
    try:
        from allin1_infer.config import Config, HarmonixConfig
        from allin1_infer.models.allinone import AllInOne
    except (ImportError, RuntimeError) as e:
        pytest.skip(f"all-in-one-infer not available: {e}")
    from omegaconf import OmegaConf

    model = AllInOne(OmegaConf.structured(Config(data=HarmonixConfig()))).eval()
    monkeypatch.setattr(sections, "_model", lambda name, device: model)
    noise = np.random.default_rng(0).normal(0, 0.1, (20 * 44100, 2)).astype(np.float32)
    stems = dict.fromkeys(["drums", "bass", "other", "vocals"], noise)
    segments = sections.predict_segments(stems, 44100)
    assert segments[0][0] == 0
    assert segments[-1][1] == pytest.approx(20, abs=0.05)
