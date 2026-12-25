"""The scripts behind `make analyse`, `make analyse-check` and `make analyse-report`."""

import _common
import analyse_check
import analyse_tracks
import httpx
import pytest


@pytest.fixture
def jamendo(tmp_path, monkeypatch):
    """Two genres with five train tracks and one test track each."""
    tracks, splits = [], []
    for i in range(12):
        file = tmp_path / f"{i}.mp3"
        file.touch()
        genre = "edm" if i < 6 else "pop"
        tracks.append({"jamendo_id": str(i), "genre_group": genre, "file": file.name})
        splits.append({"jamendo_id": str(i), "split": "test" if i in (0, 6) else "train"})
    _common.write_csv(tmp_path / "jamendo_tracks.csv", tracks)
    _common.write_csv(tmp_path / "jamendo_splits.csv", splits)
    monkeypatch.setattr(analyse_tracks, "MANIFESTS", tmp_path)
    monkeypatch.setattr(analyse_tracks, "ROOT", tmp_path)


def ids(tracks):
    return {t["jamendo_id"] for t in tracks}


def test_pick_tracks_is_even_and_never_takes_test_tracks(jamendo):
    picked = analyse_tracks.pick_tracks(4, "train")
    assert [t["genre_group"] for t in picked] == ["edm", "edm", "pop", "pop"]
    assert not ids(picked) & {"0", "6"}


def test_a_bigger_count_keeps_the_same_tracks(jamendo):
    assert ids(analyse_tracks.pick_tracks(4, "train")) < ids(analyse_tracks.pick_tracks(8, "train"))
    assert len(analyse_tracks.pick_tracks(400, "train")) == 10


def test_old_analysis_files_are_redone(tmp_path):
    path = tmp_path / "1.json"
    assert not analyse_tracks.is_current(path)
    path.write_text('{"analysis_version": 0, "old_field": 1}')
    assert not analyse_tracks.is_current(path)


def sheet_row(**cells):
    row = {"jamendo_id": "1", "bpm": "124.00", "camelot": "8A"}
    return row | {"beats_ok": "", "downbeats_ok": "", "mixxx_bpm": "", "mixxx_key": ""} | cells


def test_compare_reads_what_people_type():
    row = sheet_row(beats_ok="Y ", downbeats_ok="n", mixxx_bpm="124,5", mixxx_key="E♭m")
    expected = {"beats_ok": True, "downbeats_ok": False, "bpm": True, "key": False}
    assert analyse_check.compare(row) == expected
    assert set(analyse_check.compare(sheet_row()).values()) == {None}


def test_compare_names_the_track_with_a_bad_cell():
    with pytest.raises(SystemExit, match="track 1"):
        analyse_check.compare(sheet_row(mixxx_key="H minor"))
    with pytest.raises(SystemExit, match="track 1: beats_ok must be y or n"):
        analyse_check.compare(sheet_row(beats_ok="yes"))


def test_half_and_double_tempo_are_pointed_out():
    assert analyse_check.tempo_note(sheet_row(mixxx_bpm="62")) == "double tempo"
    assert analyse_check.tempo_note(sheet_row(mixxx_bpm="248")) == "half tempo"
    assert analyse_check.tempo_note(sheet_row(mixxx_bpm="124")) == ""


def test_verdict_waits_for_every_answer():
    assert analyse_check.verdict([True] * 9 + [False], 0.9) == "PASS"
    assert analyse_check.verdict([True] * 8 + [False] * 2, 0.9) == "FAIL"
    assert analyse_check.verdict([True, None], 0.9) == "TODO"


def test_http_errors_do_not_show_the_api_key():
    transport = httpx.MockTransport(lambda request: httpx.Response(401))
    with httpx.Client(transport=transport) as http, pytest.raises(RuntimeError) as error:
        _common.get_json(http, "https://example.com/tracks", {"client_id": "hidden-key"})
    assert "401" in str(error.value)
    assert "hidden-key" not in str(error.value)


def test_download_stops_at_the_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(_common, "MIN_FREE_GB", 0)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"x" * 3_000_000))
    with httpx.Client(transport=transport) as http:
        assert not _common.download(http, "https://example.com/a", tmp_path / "a.mp3", max_mb=1)
        assert list(tmp_path.iterdir()) == []
        assert _common.download(http, "https://example.com/a", tmp_path / "a.mp3", max_mb=5)


def test_a_finished_part_file_over_the_limit_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(_common, "MIN_FREE_GB", 0)
    (tmp_path / "a.mp3.part").write_bytes(b"x" * 2_000_000)
    transport = httpx.MockTransport(lambda request: httpx.Response(416))
    with httpx.Client(transport=transport) as http:
        assert not _common.download(http, "https://example.com/a", tmp_path / "a.mp3", max_mb=1)
    assert list(tmp_path.iterdir()) == []
