"""The long analysis run behind `make analyse-all`."""

from typing import get_args

import analyse_tracks
import pytest
from _common import write_csv
from analyse_tracks import MAX_CRASHES, Job, run

from downbeat.analysis import AudioError
from downbeat.analysis.beats import TEMPO_RANGES
from downbeat.api.schemas import Genre


@pytest.fixture
def jobs(tmp_path, monkeypatch, track):
    """Makes jobs whose analysis is instant. Files named bad... fail."""
    monkeypatch.setattr(analyse_tracks, "ROOT", tmp_path)

    def fake_analyse(path, genre_group, device):
        if path.stem.startswith("bad"):
            raise AudioError("not an audio file")
        if path.stem.startswith("crash"):
            raise RuntimeError("out of memory")
        return track(genre=genre_group, steady_tempo=path.stem != "drifts")

    monkeypatch.setattr(analyse_tracks, "analyse", fake_analyse)
    monkeypatch.setattr(analyse_tracks, "make_preview", lambda analysis, path: path.touch())
    return lambda *names: [
        Job(tmp_path / f"{n}.mp3", "edm", tmp_path / f"{n}.json", tmp_path / f"{n}.preview")
        for n in names
    ]


def test_a_failed_track_does_not_stop_the_run(jobs, capsys):
    todo = jobs("a", "bad", "crash", "drifts")
    failed = run(todo)
    assert failed == ["bad.mp3: not an audio file", "crash.mp3: out of memory"]
    analyse_tracks.print_result(todo, failed)
    assert "2/4 analysed. Tempo drifts: 1, bars uncertain: 0" in capsys.readouterr().out


def test_a_second_run_only_does_what_is_missing(jobs, capsys):
    todo = jobs("a", "b")
    run(todo)
    todo[0].preview.unlink()
    before = todo[0].out.stat().st_mtime_ns
    capsys.readouterr()
    assert run(todo) == []
    assert "2 tracks, 1 to analyse" in capsys.readouterr().out
    assert todo[0].preview.exists()
    assert todo[0].out.stat().st_mtime_ns == before  # only the preview was missing


def test_a_broken_json_file_is_analysed_again(jobs):
    todo = jobs("a")
    run(todo)
    todo[0].out.write_text("")
    assert run(todo) == []
    assert analyse_tracks.is_current(todo[0].out)


def test_many_crashes_in_a_row_stop_the_run(jobs):
    with pytest.raises(SystemExit, match="in a row"):
        run(jobs(*(f"crash{i}" for i in range(MAX_CRASHES)), "a"))
    assert len(run(jobs(*(f"bad{i}" for i in range(MAX_CRASHES + 1)), "a"))) == MAX_CRASHES + 1


def test_mixotic_takes_each_track_of_a_trusted_transition_once(tmp_path, monkeypatch):
    sources = [
        {"mix_number": "7", "position": str(i), "file": f"data/mixotic/tracks/007/0{i}_St. X.mp3"}
        for i in range(1, 5)
    ]
    pairs = [("1", "2", "1"), ("2", "3", "1"), ("3", "4", "0")]
    transitions = [
        {"mix": "007", "position_a": a, "position_b": b, "trusted": t} for a, b, t in pairs
    ]
    write_csv(tmp_path / "sources.csv", sources)
    write_csv(tmp_path / "transitions.csv", transitions)
    monkeypatch.setattr(analyse_tracks, "SOURCES", tmp_path / "sources.csv")
    monkeypatch.setattr(analyse_tracks, "TRANSITIONS", tmp_path / "transitions.csv")
    monkeypatch.setattr(analyse_tracks, "ROOT", tmp_path)
    for row in sources:
        (tmp_path / row["file"]).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / row["file"]).touch()

    found = analyse_tracks.mixotic_jobs()
    assert [j.audio.name for j in found] == ["01_St. X.mp3", "02_St. X.mp3", "03_St. X.mp3"]
    assert found[0].out == analyse_tracks.MIXOTIC_OUT / "007" / "01_St. X.json"


def test_the_library_can_be_filled_without_mixotic_audio(monkeypatch, capsys):
    monkeypatch.setattr(analyse_tracks, "mixotic_jobs", lambda: [])
    monkeypatch.setattr("sys.argv", ["analyse_tracks.py", "--mixotic"])
    analyse_tracks.main()  # no error, so `make analyse-all` doesn't fail
    assert "No Mixotic audio" in capsys.readouterr().out


def test_the_api_knows_the_same_genres_as_the_analysis():
    assert set(get_args(Genre)) == set(TEMPO_RANGES)
