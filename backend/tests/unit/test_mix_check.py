"""The script behind `make mix-check` and `make mix-report`."""

from collections import Counter

import mix_check
import pytest
from _common import read_csv, write_csv
from mix_check import FIELDS, MAX_PER_SONG, check_all_pairs, keep_ratings, pick_pairs, report


def row(variant, technique="cut", rating="", score="0.900"):
    values = [
        "1",
        "2",
        "edm into pop",
        str(variant),
        technique,
        "80",
        "0",
        "0.90",
        score,
        rating,
        "",
    ]
    return dict(zip(FIELDS, values, strict=True))


def write(path, rows):
    write_csv(path, rows, FIELDS)


def test_only_good_matches_are_picked_and_no_song_too_often(track):
    tracks = {f"fits {i}": track() for i in range(5)}
    tracks |= {
        "far": track(80, camelot="8B", bar_levels=[[-20.0, -20.0, -50.0, -90.0, -60.0]] * 96),
        "drifts": track(steady_tempo=False),
    }
    pairs = pick_pairs(check_all_pairs(tracks), tracks, 20)
    assert pairs and all(name.startswith("fits") for pair in pairs for name in pair)
    assert max(Counter(x for x, _ in pairs).values()) <= MAX_PER_SONG
    assert len({frozenset(p) for p in pairs}) == len(pairs)


def test_short_tracks_are_left_out(track, capsys):
    tracks = {"1": track(), "2": track(), "3": track(song=[("verse", 10)])}
    assert check_all_pairs(tracks) == [("1", "2"), ("2", "1")]
    assert "it has 10 bars" in capsys.readouterr().out


def test_ratings_are_kept_only_for_the_same_mix():
    old = [row(1, rating="4"), row(2, rating="2")]
    new = [row(1), row(2, score="0.800")]
    keep_ratings(new, old)
    assert [r["rating"] for r in new] == ["4", ""]


def test_report(tmp_path, capsys):
    sheet = tmp_path / "sheet.csv"
    write(sheet, [row(1, rating="4.5"), row(2, rating="3"), row(3, "echo_out", "1"), row(4)])
    report(sheet)
    out = capsys.readouterr().out
    assert "cut           2/2 playable" in out
    assert "FAIL 67% playable, target 85% (3/4 rated)" in out

    write(sheet, [row(1, rating="45")])
    with pytest.raises(SystemExit, match="variant 1: rating must be 1 to 5"):
        report(sheet)
    with pytest.raises(SystemExit, match="make mix-check"):
        report(tmp_path / "none.csv")


def test_a_sheet_from_before_the_fit_column_still_loads():
    old = row(1, rating="4")
    del old["fit"]
    new = [row(1)]
    keep_ratings(new, [old])
    assert new[0]["rating"] == ""


@pytest.fixture
def two_songs(track, tmp_path, monkeypatch):
    monkeypatch.setattr(mix_check, "ROOT", tmp_path)
    monkeypatch.setattr(mix_check, "CLIPS", tmp_path / "clips")
    monkeypatch.setattr(mix_check, "MANIFESTS", tmp_path)
    monkeypatch.setattr(mix_check, "SHEET", tmp_path / "mix_check.csv")
    monkeypatch.setattr(mix_check, "analysed_tracks", lambda: {"3": track(), "4": track()})
    monkeypatch.setattr(mix_check, "write_variants", lambda *args: None)


def test_new_pairs_do_not_replace_a_rated_sheet(tmp_path, two_songs):
    old = [row(1, rating="4.5")]
    write(tmp_path / "mix_check.csv", old)
    mix_check.make_clips(1)
    assert read_csv(tmp_path / "mix_check_old1.csv") == old
    assert {r["a"] for r in read_csv(tmp_path / "mix_check.csv")} <= {"3", "4"}


def test_a_kept_sheet_does_not_start_a_new_round(tmp_path, two_songs):
    sheet = tmp_path / "mix_check.csv"
    mix_check.make_clips(1)
    [made] = read_csv(sheet)
    write(sheet, [made | {"score": "0.111", "rating": "4"}])  # the mixer has changed since then
    mix_check.make_clips(1)
    mix_check.make_clips(1)
    assert read_csv(sheet) == [made]
