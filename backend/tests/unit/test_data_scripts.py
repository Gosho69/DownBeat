"""The scripts that download and choose the training data: no run may lose files or answers."""

import re

import _common
import httpx
import jamendo_download
import mixotic_find_sources
import pytest
from _common import MANIFESTS, keep_old_sheet, read_csv, write_csv


def test_a_stopped_or_empty_write_keeps_the_old_csv(tmp_path):
    path = tmp_path / "ratings.csv"
    write_csv(path, [{"clip": "a", "rating": "5"}])
    before = path.read_bytes()

    def stopped():
        yield {"clip": "a", "rating": "5"}
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        write_csv(path, stopped(), ["clip", "rating"])
    with pytest.raises(ValueError, match="ratings.csv"):
        write_csv(path, [])
    assert path.read_bytes() == before


def test_a_sheet_is_kept_only_if_answers_would_be_lost(tmp_path):
    sheet = tmp_path / "mix_check.csv"
    rows = [{"a": "1", "rating": "5"}, {"a": "2", "rating": ""}]
    write_csv(sheet, rows)
    keep_old_sheet(sheet, [{"a": "1"}], ["a"], ["rating"])  # only the row without an answer goes
    assert list(tmp_path.iterdir()) == [sheet]
    write_csv(tmp_path / "mix_check_round1.csv", rows)
    keep_old_sheet(sheet, [{"a": "3"}], ["a"], ["rating"])
    assert read_csv(tmp_path / "mix_check_round2.csv") == rows


def fake_jamendo(request):
    if request.url.host != "api.jamendo.com":
        return httpx.Response(200, content=b"sound")
    track_id = request.url.params["id"]  # a search by tag would fail here
    gone = track_id == "2"
    track = {"audiodownload_allowed": not gone, "audiodownload": f"https://files.test/{track_id}"}
    return httpx.Response(200, json={"headers": {"status": "success"}, "results": [track]})


def test_a_second_jamendo_run_keeps_the_manifest(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(_common, "MIN_FREE_GB", 0)
    monkeypatch.setenv("JAMENDO_CLIENT_ID", "x")
    monkeypatch.setattr("sys.argv", ["jamendo_download.py"])
    monkeypatch.setattr(jamendo_download.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(jamendo_download, "ROOT", tmp_path)
    monkeypatch.setattr(jamendo_download, "MANIFESTS", tmp_path)
    monkeypatch.setattr(jamendo_download, "MANIFEST", tmp_path / "jamendo_tracks.csv")
    http = httpx.Client(transport=httpx.MockTransport(fake_jamendo))
    monkeypatch.setattr(jamendo_download, "client", lambda: http)

    rows = read_csv(MANIFESTS / "jamendo_tracks.csv")[:3]
    rows = [r | {"jamendo_id": str(i), "file": f"{i}.mp3"} for i, r in enumerate(rows, 1)]
    write_csv(tmp_path / "jamendo_tracks.csv", rows)
    (tmp_path / "1.mp3").write_bytes(b"old")
    jamendo_download.main()
    assert read_csv(tmp_path / "jamendo_tracks.csv") == rows
    assert (tmp_path / "1.mp3").read_bytes() == b"old"
    assert not (tmp_path / "2.mp3").exists() and "no longer offers" in capsys.readouterr().out
    assert (tmp_path / "3.mp3").read_bytes() == b"sound"


def test_a_search_without_download_keeps_the_file_column(tmp_path, monkeypatch):
    entry = {"mix_number": "1", "position": "2", "artist": "Benfay", "title_and_label": "Jack 06"}
    write_csv(tmp_path / "mixotic_tracklists.csv", [entry])
    match = {"score": 1.0, "ia_identifier": "x", "ia_file": "jack.mp3", "ia_title": "Jack"}
    monkeypatch.setattr(mixotic_find_sources, "MANIFESTS", tmp_path)
    monkeypatch.setattr(mixotic_find_sources, "search_items", lambda http, e: [{}])
    monkeypatch.setattr(mixotic_find_sources, "best_file", lambda http, items, e: dict(match))
    monkeypatch.setattr("sys.argv", ["mixotic_find_sources.py", "--mixes", "1"])
    mixotic_find_sources.main()
    (row,) = read_csv(tmp_path / "mixotic_sources.csv")
    assert row["file"] == "data/mixotic/tracks/001/02_Jack.mp3"


def test_downloading_the_sources_does_not_change_the_manifest(tmp_path, monkeypatch):
    before = (MANIFESTS / "mixotic_sources.csv").read_bytes()
    (tmp_path / "mixotic_sources.csv").write_bytes(before)
    monkeypatch.setattr(mixotic_find_sources, "MANIFESTS", tmp_path)
    monkeypatch.setattr(mixotic_find_sources, "download", lambda http, url, dest: True)
    mixotic_find_sources.download_from_csv(set(range(1, 301)))
    assert (tmp_path / "mixotic_sources.csv").read_bytes() == before


def test_manifests_hold_no_nd_library_song_and_no_private_path():
    assert not any("-nd" in r["licence_url"] for r in read_csv(MANIFESTS / "jamendo_tracks.csv"))
    for path in MANIFESTS.glob("*.csv"):
        assert not re.search(r"/Users/|/home/|client_id", path.read_text(encoding="utf-8")), path
