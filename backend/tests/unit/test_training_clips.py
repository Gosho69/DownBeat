"""The training clips: DJ points, splits, recipes, and the sound of one transition."""

from collections import Counter
from itertools import product

import clips_check
import numpy as np
import pytest
import training_clips
from mistakes import CORRECT, Mix
from training_clips import Transition, dj_mix, mixotic_rows, pick_pairs, recipes, render_row

from downbeat.analysis.audio import Audio
from downbeat.features.clips import LEVEL, MODEL_SR
from downbeat.mixing.plan import Candidate
from downbeat.mixing.tempo import match_tempo

SR = 44100


def transition(a, b, c, group="g"):
    return Transition(group, "jamendo", "train", "1", "2", Mix(a, b, match_tempo(a, b), c))


def with_beats(track, first_bar=0, **changes):
    """A track whose first bar comes after some beats."""
    made = track(**changes)
    step = 60 / made.bpm
    made.bars = [t + first_bar * step for t in made.bars]
    made.beats = [i * step for i in range(4 * len(made.bars) + first_bar)]
    return made


@pytest.mark.parametrize("bars", [4, 8, 16, 32])
@pytest.mark.parametrize("agreement", [0.4, 1.0])
def test_the_bars_of_the_dj_are_kept(track, bars, agreement):
    a = with_beats(track, 1, bpm=120, downbeat_agreement=agreement)
    b = with_beats(track, 2, bpm=124)
    point = {"beat_a": 1 + 48 * 4, "beat_b": 2 + 8 * 4, "overlap_beats": bars * 4}
    c = dj_mix(point, a, b).c
    assert (c.exit_bar, c.entry_bar, c.length_bars) == (48, 8, bars)


def test_dj_points_we_cannot_use_say_why(track):
    a, b = with_beats(track, bpm=120), with_beats(track, bpm=124)
    point = {"beat_a": 48 * 4, "beat_b": 8 * 4, "overlap_beats": 64}
    assert dj_mix(point | {"beat_b": 8 * 4 + 2}, a, b) == "bars don't meet"
    assert dj_mix(point, a, with_beats(track, bpm=150)) == "tempo"
    drifting = with_beats(track, bpm=124, steady_tempo=False)
    assert dj_mix(point | {"beat_b": 8 * 4 + 2}, a, drifting) == "tempo"
    a, b = (with_beats(track, bpm=bpm, vocals=range(96)) for bpm in (120, 124))
    assert dj_mix(point, a, b) == "no clean place"


def test_a_song_is_found_where_the_dj_played_it():
    pytest.importorskip("librosa")
    from dj_bars import find_places, meeting_point

    rng = np.random.default_rng(0)
    a, b = rng.normal(size=(2, 200, 160))
    mix = np.concatenate([a[100:148], (a[148:164] + b[20:36]) / 2, b[36:100]])
    places = {"a": find_places(mix, a), "b": find_places(mix, b)}
    places["beats"] = list(np.arange(len(mix) + 1) * 0.5)
    point = meeting_point(places)
    assert point["beat_a"] - point["beat_b"] == 148 - 20
    assert abs(point["beat_a"] + point["overlap_beats"] / 2 - 156) <= 4  # the middle of the blend
    places["beats"] = [t + (i > 60) * 0.5 for i, t in enumerate(places["beats"])]
    assert meeting_point(places) == "beats of the mix unclear"
    places["b"] = find_places(mix, rng.normal(size=(200, 160)))
    assert meeting_point(places) == "song not found"


def test_real_mixotic_rows_share_no_dj_and_no_song_between_splits():
    rows = mixotic_rows()
    assert Counter(r["split"] for r in rows)["train"] > 150
    for what in ("dj", "songs"):
        seen = {s: set() for s in ("train", "val", "test")}
        for r in rows:
            seen[r["split"]] |= {r["dj"]} if what == "dj" else r["songs"]
        assert not seen["train"] & (seen["val"] | seen["test"])
        assert not seen["val"] & seen["test"]


def test_pairs_are_balanced_and_the_same_every_run(track):
    genres = ("edm", "pop", "hiphop")
    tracks = {f"{g}{i}": track(genre=g) for g, i in product(genres, range(8))}
    pairs = pick_pairs(tracks, "val")
    assert pairs == pick_pairs(dict(reversed(tracks.items())), "val")
    assert set(Counter(tracks[y].genre_group for _, y in pairs).values()) == {15}
    assert max(Counter(x for x, _ in pairs).values()) <= training_clips.MAX_PER_SONG


def test_one_song_more_changes_few_pairs(track):
    tracks = {str(i): track(genre="pop") for i in range(20)}
    before = pick_pairs(tracks, "val")
    after = pick_pairs(tracks | {"new": track(genre="pop")}, "val")
    assert len(set(before) - set(after)) <= sum("new" in p for p in after)


def test_recipes_break_one_thing_and_hide_it_from_the_numbers(track):
    t = transition(track(), track(122), Candidate("bass_swap", 64, 0, 16))
    rows = recipes(t)
    assert rows == recipes(t)
    correct = rows[0]
    assert correct["kind"] == CORRECT
    same = ("exit_bar", "entry_bar", "b_rate", "b_shift_s", "semitones_b")
    changes = {"beats": {"b_shift_s"}, "tempo": {"b_rate"}, "key": {"semitones_b"}, "bass": set()}
    numbers = list(correct)[list(correct).index("semitones_b") + 1 :]
    assert "downbeat_error" in numbers and "tempo_gap" in numbers
    for row in rows[1:]:
        if row["kind"] in changes:
            assert {f for f in same if row[f] != correct[f]} == changes[row["kind"]]
            differ = {f for f in numbers if row[f] != correct[f]}
            assert differ == ({"key_distance"} if row["kind"] == "key" else set())
            assert row["clip"] != correct["clip"] and row["clip_a"] == correct["clip_a"]


def test_the_manifest_holds_no_path(track):
    a = track(file="/Users/someone/data/a.mp3")
    for row in recipes(transition(a, a, Candidate("cut", 64, 16, 0))):
        assert not any("/Users" in str(v) or ".mp3" in str(v) for v in row.values())


def test_transposing_does_not_tell_good_from_broken(track):
    c = Candidate("filter_sweep", 64, 8, 8)
    moved = Counter()
    for i in range(200):
        rows = {r["kind"]: r for r in recipes(transition(track(), track(), c, f"g{i}"))}
        for kind in (CORRECT, "key"):
            moved[kind] += rows[kind]["semitones_b"] != 0
        assert rows["beats"]["semitones_a"] == rows["beats"]["semitones_b"]
    assert abs(moved[CORRECT] - 100) < 30 and moved["key"] == 200 - moved[CORRECT]


def test_every_clip_has_the_same_length_and_loudness(track):
    pytest.importorskip("python_stretch")
    a, b = track(120), track(122)
    noise = np.random.default_rng(0).normal(0, 0.1, (int(200 * SR), 2)).astype(np.float32)
    for c in (Candidate("bass_swap", 64, 0, 16), Candidate("cut", 64, 16, 0)):
        for row in recipes(transition(a, b, c)):
            clips = render_row(row, Audio(noise, SR), Audio(noise * 0.3, SR), a, b)
            assert [len(x) / MODEL_SR for _, x in clips] == [20, 10, 10]
            for _, x in clips:
                assert np.sqrt(np.mean(x**2)) == pytest.approx(LEVEL, rel=1e-3)
                assert np.abs(x[: MODEL_SR // 10]).max() > 0  # no silence at the start


def test_the_heard_part_is_the_same_as_from_the_whole_songs(track, monkeypatch):
    """The songs are cut before rendering, only to save time."""
    pytest.importorskip("python_stretch")
    a, b = track(120), track(120)
    noise = np.random.default_rng(0).normal(0, 0.1, (int(200 * SR), 2)).astype(np.float32)
    row = recipes(transition(a, b, Candidate("eq_blend", 32, 16, 32)))[0]
    row |= {"semitones_a": 0, "semitones_b": 0}
    short = render_row(row, Audio(noise, SR), Audio(noise, SR), a, b)[0][1]
    monkeypatch.setattr(training_clips, "MARGIN_S", 60.0)
    whole = render_row(row, Audio(noise, SR), Audio(noise, SR), a, b)[0][1]
    assert np.abs(short - whole).max() < 0.01 * np.abs(whole).max()


def test_the_broken_clip_is_not_always_the_same_one_of_the_two():
    rows = [
        {"clip": f"{kind}{i}", "group": i, "kind": kind, "split": "train"}
        | {"genre_a": "edm", "genre_b": "edm"}
        for i in range(500)
        for kind in (CORRECT, "beats")
    ]
    sheet = clips_check.pick(rows, 40)
    assert 10 <= sum(r["clip_1"].startswith("beats") for r in sheet) <= 30


def test_check_sheet_hides_the_answer_and_the_report_finds_it(track, tmp_path, monkeypatch, capsys):
    ts = [transition(track(), track(), Candidate("cut", 64, 16, 0), f"g{i}") for i in range(20)]
    rows = [r for t in ts for r in recipes(t)]
    sheet = clips_check.pick(rows, 10)
    kinds = {r["clip"]: r["kind"] for r in rows}
    first = Counter(kinds[r["clip_1"]] == CORRECT for r in sheet)
    assert first[True] and first[False]
    assert all(kinds[r["clip_1"]] != kinds[r["clip_2"]] for r in sheet)

    more = [transition(track(), track(), Candidate("cut", 64, 16, 0), f"h{i}") for i in range(2)]
    later = clips_check.pick([r for t in more for r in recipes(t)] + rows, 10)
    pairs = [{(r["clip_1"], r["clip_2"]) for r in s} for s in (sheet, later)]
    assert len(pairs[0] - pairs[1]) <= 2 * len(set(r["kind"] for r in sheet))

    for r in sheet:
        r["notes"] = ""
        r["broken"] = "2" if kinds[r["clip_1"]] == CORRECT else "1"
        if r["kind"] == "phrase":
            r["broken"] = "?"
    monkeypatch.setattr(clips_check, "MANIFEST", tmp_path / "clips.csv")
    monkeypatch.setattr(clips_check, "SHEET", tmp_path / "sheet.csv")
    clips_check.write_csv(tmp_path / "clips.csv", rows)
    clips_check.write_csv(tmp_path / "sheet.csv", sheet, clips_check.FIELDS)
    clips_check.report()
    out = capsys.readouterr().out
    assert "ok   downbeat  10/10" in out and "FAIL phrase    0/10" in out


def test_stopping_dj_bars_keeps_what_was_measured(tmp_path, monkeypatch):
    pytest.importorskip("librosa")
    import dj_bars

    places = tmp_path / "dj_bars.json"
    places.write_text("{}")
    row = {"mix": "001", "position_a": "1", "a": {"file": "a"}, "b": {"file": "b"}}
    monkeypatch.setattr(dj_bars, "PLACES", places)
    monkeypatch.setattr(dj_bars, "read_csv", lambda path: [{"number": "1", "file": "mix.mp3"}])
    monkeypatch.setattr(dj_bars, "mixotic_rows", lambda: [row])
    monkeypatch.setattr(dj_bars, "mixotic_analysis", lambda file: tmp_path)
    monkeypatch.setattr(dj_bars, "measure", lambda row, file: {})

    def stopped(path, text):
        path.open("w").write(text[:3])
        raise KeyboardInterrupt

    monkeypatch.setattr(type(places), "write_text", stopped)
    with pytest.raises(KeyboardInterrupt):
        dj_bars.main()
    assert places.read_text() == "{}"
