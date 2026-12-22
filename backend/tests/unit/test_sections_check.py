"""The scripts behind `make sections-check` and `make sections-report`."""

import pytest
import sections_check
from sections_check import answers, keep_answers, section_rows

from downbeat.analysis import Analysis
from downbeat.analysis.sections import Section


@pytest.fixture
def analysis():
    levels = [[-20, -20, -20, -60, -20]] * 4 + [[-20, -20, -20, -15, -20]] * 4
    return Analysis(
        file="a.mp3", duration_s=16.0, genre_group="pop", bpm=120.0, offset_s=0.0,
        steady_tempo=True, grid_error_ms=0.0, octave_fix="none", downbeat_agreement=1.0,
        key="A minor", camelot="8A", key_confidence=1.0, lufs=-14.0, peak_db=0.0, beats=[],
        downbeats=[], bars=[float(i) for i in range(0, 16, 2)], phrases=[], bar_levels=levels,
        sections=[Section("intro", 0.0, 8.0, 0, 4), Section("verse", 8.0, 16.0, 4, 4)],
    )  # fmt: skip


def test_one_row_per_section(analysis):
    first, second = section_rows("1", "Song", analysis)
    assert (first["start"], first["label"], first["vocals"]) == ("0:00.0", "intro", "n")
    assert (second["start"], second["label"], second["vocals"]) == ("0:08.0", "verse", "y")
    assert (first["boundary_ok"], first["preview_ok"]) == ("-", "")
    assert (second["boundary_ok"], second["preview_ok"]) == ("", "-")


def test_answers_are_kept_only_for_the_same_section(analysis):
    old = section_rows("1", "Song", analysis)
    for row in old:
        row["vocals_ok"] = "y"
    analysis.sections[1].label = "chorus"
    new = section_rows("1", "Song", analysis)
    keep_answers(new, old)
    assert [r["vocals_ok"] for r in new] == ["y", ""]


def test_answers_skip_cells_that_are_not_asked():
    rows = [{"jamendo_id": "1", "section": str(i), "x": v} for i, v in enumerate("-Yn")]
    assert answers(rows, "x") == [True, False]
    assert answers([*rows, {"jamendo_id": "1", "section": "4", "x": ""}], "x")[-1] is None
    with pytest.raises(SystemExit, match="track 1, section 9"):
        answers([{"jamendo_id": "1", "section": "9", "x": "maybe"}], "x")


def test_report_without_a_sheet_says_what_to_run(tmp_path, monkeypatch):
    monkeypatch.setattr(sections_check, "SHEET", tmp_path / "none.csv")
    with pytest.raises(SystemExit, match="make sections-check"):
        sections_check.report()
