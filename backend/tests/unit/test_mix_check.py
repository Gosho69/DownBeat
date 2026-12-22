"""The script behind `make mix-check` and `make mix-report`."""

import pytest
from _common import write_csv
from mix_check import FIELDS, check_all_pairs, keep_ratings, pick_pairs, report

from downbeat.analysis.beats import TEMPO_RANGES


def row(variant, technique="cut", rating="", score="0.900"):
    values = ["1", "2", "edm into pop", str(variant), technique, "80", "0", score, rating, ""]
    return dict(zip(FIELDS, values, strict=True))


def write(path, rows):
    write_csv(path, rows, FIELDS)


def test_half_of_the_pairs_stay_in_one_genre(track):
    tracks = {f"{genre}{i}": track(genre=genre) for genre in TEMPO_RANGES for i in range(2)}
    pairs = pick_pairs(check_all_pairs(tracks), tracks, 6)
    same = [x[:-1] == y[:-1] for x, y in pairs]
    assert (len(set(pairs)), sum(same)) == (6, 3)


def test_short_tracks_are_left_out(track, capsys):
    tracks = {"1": track(), "2": track(), "3": track(song=[("verse", 10)])}
    assert check_all_pairs(tracks) == [("1", "2"), ("2", "1")]
    assert "only 10 bars" in capsys.readouterr().out


def test_ratings_are_kept_only_for_the_same_mix():
    old = [row(1, rating="4"), row(2, rating="2")]
    new = [row(1), row(2, score="0.800")]
    keep_ratings(new, old)
    assert [r["rating"] for r in new] == ["4", ""]


def test_report(tmp_path, capsys):
    sheet = tmp_path / "sheet.csv"
    write(sheet, [row(1, rating="5"), row(2, rating="3"), row(3, "echo_out", "1"), row(4)])
    report(sheet)
    out = capsys.readouterr().out
    assert "cut           2/2 playable" in out
    assert "FAIL 67% playable, target 80% (3/4 rated)" in out

    write(sheet, [row(1, rating="45")])
    with pytest.raises(SystemExit, match="variant 1: rating must be 1 to 5"):
        report(sheet)
    with pytest.raises(SystemExit, match="make mix-check"):
        report(tmp_path / "none.csv")
