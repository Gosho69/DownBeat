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


def cues(a, b, exit_bar, entry_bar, bars, a_early=0, b_late=0, mix_bpm=120):
    """What align_mix.py reports for a blend, if it loses the songs some beats too early."""
    a_beats, b_beats = -a_early, bars * 4 + b_late  # last clear beat of A, first of B
    gap = b_beats - a_beats
    return {
        "length_beats": str(-gap),
        "mix_end_s": "100.0",
        "mix_start_s": str(100 + gap * 60 / mix_bpm),
        "cue_out_a_s": str(a.bars[exit_bar] + a_beats * 60 / a.bpm),
        "cue_in_b_s": str(b.bars[entry_bar] + b_beats * 60 / b.bpm),
    }


@pytest.mark.parametrize("bars", [4, 8, 16, 32])
@pytest.mark.parametrize(("early", "late"), [(0, 0), (3, 2), (-5, 4)])
def test_the_bars_of_the_dj_are_found_again(track, bars, early, late):
    a, b = track(120), track(124)
    c = dj_mix(cues(a, b, 48, 8, bars, early, late, 122), a, b).c
    assert (c.exit_bar, c.entry_bar, c.length_bars) == (48, 8, bars)


def test_dj_points_we_cannot_use_say_why(track):
    a, b = track(120), track(124)
    row = cues(a, b, 48, 8, 16)
    singer = track(120, vocals=range(96))
    assert dj_mix(row, a, track(150)) == "tempo"
    assert dj_mix(row | {"length_beats": "32"}, a, b) == "cues overlap"
    assert dj_mix(cues(a, b, 48, 8, 16, mix_bpm=60), a, b) == "half or double tempo"
    slipped = row | {"cue_in_b_s": str(float(row["cue_in_b_s"]) + 60 / b.bpm)}  # by one beat
    assert dj_mix(slipped, a, b) == "bars don't meet"
    assert dj_mix(row, singer, track(124, vocals=range(96))) == "no clean place"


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


def test_check_sheet_hides_the_answer_and_the_report_finds_it(track, tmp_path, monkeypatch, capsys):
    ts = [transition(track(), track(), Candidate("cut", 64, 16, 0), f"g{i}") for i in range(20)]
    rows = [r for t in ts for r in recipes(t)]
    sheet = clips_check.pick(rows, 10)
    kinds = {r["clip"]: r["kind"] for r in rows}
    first = Counter(kinds[r["clip_1"]] == CORRECT for r in sheet)
    assert first[True] and first[False]
    assert all(kinds[r["clip_1"]] != kinds[r["clip_2"]] for r in sheet)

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
