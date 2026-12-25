"""MixScorer in the app: which plans it compares, what it changes, and when the rules decide."""

import copy
import json
from collections import Counter

import blind_test
import numpy as np
import pytest
from rq.timeouts import JobTimeoutException

from downbeat.analysis.audio import Audio
from downbeat.core.settings import Settings
from downbeat.features.clips import entry_clip, exit_clip, mix_clip
from downbeat.features.transition import transition_features
from downbeat.mixing import build_variants
from downbeat.mixing.plan import Candidate
from downbeat.mixing.rules import score_candidate
from downbeat.mixing.tempo import match_tempo
from downbeat.mixing.tutorial import write_tutorial
from downbeat.mixing.variants import make_plan, similar_plans, within_limits
from downbeat.render.transition import render_transition
from downbeat.scorer import pick


@pytest.fixture
def model_there(tmp_path, monkeypatch):
    monkeypatch.setattr(pick.settings, "use_mixscorer", True)
    monkeypatch.setattr(pick.settings, "models_dir", tmp_path)
    pick.model_path().parent.mkdir(parents=True)
    pick.model_path().touch()


def place(plan):
    return plan.exit_bar, plan.entry_bar


def moves(plan):
    return plan.technique, plan.length_bars, plan.lead_bars


def vocal_score(plan):
    return next(r.score for r in plan.reasons if r.term == "vocals")


SONG = (("intro", 16), ("chorus", 32), ("break", 16), ("chorus", 16), ("outro", 16))
# Many choruses, so there are many good places.
LONG = (("intro", 16), *(("chorus", 16), ("break", 8)) * 3, ("chorus", 16), ("outro", 16))


def plan_at(a, b, technique, length, exit_bar, entry_bar, lead=0):
    c, tempo = Candidate(technique, exit_bar, entry_bar, length, lead), match_tempo(a, b)
    return make_plan(a, b, c, tempo, *score_candidate(a, b, c, tempo))


@pytest.mark.parametrize("song, number", [(SONG, 1), (LONG, 3)])
def test_similar_plans_have_the_same_moves_at_other_bars(track, song, number):
    a, b = track(song=song), track(124, song=song)
    exits, entries, most = set(), set(), 0
    for plan in build_variants(a, b):
        others = similar_plans(a, b, plan)
        most = max(most, len(others))
        for other in others:
            assert moves(other) == moves(plan) and other.ramps == plan.ramps
            assert place(other) != place(plan)
            assert other == plan_at(
                a, b, plan.technique, plan.length_bars, *place(other), plan.lead_bars
            )
            assert plan.score - 0.05 <= other.score
            exits.add(other.exit_bar - plan.exit_bar)
            entries.add(other.entry_bar - plan.entry_bar)
    assert most == number
    assert len(exits) > 1 and (len(entries) > 1 or song is SONG)


def test_similar_plans_never_have_more_singing_on_top_of_singing(track):
    a, b = track(vocals=range(0, 96, 2)), track(124, vocals=range(16, 48))
    plans = build_variants(a, b)
    worse = 0
    for plan in plans:
        assert all(vocal_score(p) >= vocal_score(plan) for p in similar_plans(a, b, plan))
        best = copy.deepcopy(plan)
        next(r for r in best.reasons if r.term == "vocals").score = 2.0
        worse += len(similar_plans(a, b, plan))
        assert similar_plans(a, b, best) == []  # nothing is as good for the vocals
    assert worse


def test_plans_must_be_different_enough(track):
    a, b = track(), track(124)

    def limits(*plans):
        return within_limits([plan_at(a, b, *plan) for plan in plans])

    four = [("cut", 0), ("short_blend", 8), ("bass_swap", 16), ("eq_blend", 16)]
    assert limits(*[(*m, 64, 16) for m in four[:3]])
    assert not limits(*[(*m, 64, 16) for m in four])  # one place, four times
    assert limits(*[(*m, 48 + 8 * i, 16) for i, m in enumerate(four[:3])])
    assert not limits(*[(*m, 48 + 8 * i, 16) for i, m in enumerate(four)])  # one entry, four times
    assert not limits(("eq_blend", 16, 64, 16), ("eq_blend", 32, 64, 16))  # one technique, twice


def test_the_best_sound_wins_and_the_rest_of_the_plan_follows(track, model_there, monkeypatch):
    a, b = track(), track(124)
    rules = build_variants(a, b)
    # It likes early exits, which the rules don't look at.
    monkeypatch.setattr(
        pick, "sound_scores", lambda a, b, plans, device: [-p.exit_bar for p in plans]
    )
    chosen = pick.pick_by_sound(a, b, rules)
    assert len(chosen) == 5 and within_limits(chosen)
    assert Counter(moves(p) for p in chosen) == Counter(moves(p) for p in rules)
    assert sum(p.exit_bar for p in chosen) < sum(p.exit_bar for p in rules)
    assert [p.score for p in chosen] == sorted((p.score for p in chosen), reverse=True)
    for plan in chosen:
        assert plan.tutorial == write_tutorial(a, b, plan)
        assert ("sound" in [r.term for r in plan.reasons]) == (plan.scored_by == pick.NAME)
    # The plans that came in are not changed, so they are still there if something fails.
    assert {p.scored_by for p in rules} == {"b0"}


def test_choose_takes_the_highest_score_that_keeps_the_five_different(track):
    a, b = track(), track(124)
    first = [plan_at(a, b, "bass_swap", 16, exit_bar, 16) for exit_bar in (48, 56, 64)]
    second = [plan_at(a, b, "bass_swap", 16, exit_bar, 16) for exit_bar in (72, 64, 80)]
    alone = [plan_at(a, b, "cut", 0, 48, 32)]
    points = dict(zip(map(pick.key, first), (1.0, 2.0, 3.0), strict=True))
    points |= {pick.key(second[0]): 0.0, pick.key(second[2]): -1.0, pick.key(alone[0]): 0.0}
    chosen = pick.choose(a, b, [first, second, alone], points)
    by_place = {place(p): p for p in chosen}
    # The first group took bar 64, so the second one can only choose between 72 and 80.
    assert set(by_place) == {(64, 16), (72, 16), (48, 32)}
    moved = by_place[64, 16]
    assert moved.scored_by == pick.NAME
    assert moved.reasons[-1].text.startswith("MixScorer compared 3 places")
    assert by_place[72, 16].reasons[-1].text.startswith("MixScorer compared 2 places")
    assert by_place[48, 32].scored_by == "b0"


def test_the_rules_keep_their_plan_when_it_sounds_best(track, model_there, monkeypatch):
    a, b = track(), track(124)
    rules = build_variants(a, b)
    monkeypatch.setattr(pick, "sound_scores", lambda a, b, plans, device: [0.0] * len(plans))
    chosen = pick.pick_by_sound(a, b, rules)
    assert [place(p) for p in chosen] == [place(p) for p in rules]
    assert [p.tutorial for p in chosen] == [p.tutorial for p in rules]
    assert pick.NAME in {p.scored_by for p in chosen}
    assert {p.scored_by for p in rules} == {"b0"}


def test_it_is_off_unless_the_settings_turn_it_on(track, model_there, monkeypatch):
    assert Settings.model_fields["use_mixscorer"].default is False
    monkeypatch.setattr(pick.settings, "use_mixscorer", False)
    monkeypatch.setattr(pick, "sound_scores", None)
    a, b = track(), track(124)
    plans = build_variants(a, b)
    assert pick.pick_by_sound(a, b, plans) is plans


def test_the_worker_loads_the_models_before_the_first_mix(model_there, monkeypatch, caplog):
    loaded = []
    monkeypatch.setattr(pick, "load_scorer", loaded.append)
    monkeypatch.setattr(pick, "load_muq", loaded.append)
    monkeypatch.setattr(pick, "default_device", lambda: "cpu")  # the real one needs torch
    pick.warm_up()
    assert loaded == [pick.model_path(), "cpu"]
    monkeypatch.setattr(pick, "load_muq", lambda device: 1 / 0)
    pick.warm_up()  # no internet, for example: the worker still starts
    assert "can't be loaded" in caplog.text
    loaded.clear()
    monkeypatch.setattr(pick.settings, "use_mixscorer", False)
    pick.warm_up()
    monkeypatch.setattr(pick.settings, "use_mixscorer", True)
    pick.model_path().unlink()
    pick.warm_up()
    assert loaded == []


def test_the_worker_warms_up_before_it_takes_jobs(monkeypatch):
    from downbeat.worker import main

    steps = []

    def connect(self, *args, **kwargs):
        steps.append("connect")  # first, see main()
        self._stop_requested = False

    monkeypatch.setattr(main.SimpleWorker, "__init__", connect)
    monkeypatch.setattr(main.SimpleWorker, "work", lambda self: steps.append("work"))
    for name in ("fail_interrupted", "queue_waiting", "warm_up"):
        monkeypatch.setattr(main, name, lambda name=name: steps.append(name))
    main.main()
    assert steps == ["connect", "fail_interrupted", "queue_waiting", "warm_up", "work"]


def test_without_a_model_the_rules_decide(track, tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(pick.settings, "use_mixscorer", True)
    monkeypatch.setattr(pick.settings, "models_dir", tmp_path)
    monkeypatch.setattr(pick, "sound_scores", None)
    a, b = track(), track(124)
    plans = build_variants(a, b)
    assert pick.pick_by_sound(a, b, plans) is plans
    assert "rules decide alone" in caplog.text


def test_if_the_model_fails_the_rules_decide(track, model_there, caplog):
    a, b = track(), track(124)
    plans = build_variants(a, b)
    before = copy.deepcopy(plans)
    assert pick.pick_by_sound(a, b, plans) == before
    assert "MixScorer failed" in caplog.text
    assert {p.scored_by for p in plans} == {"b0"}


def test_the_time_limit_of_the_worker_still_stops_the_mix(track, model_there, monkeypatch):
    def too_slow(a, b, plans, device):
        raise JobTimeoutException

    monkeypatch.setattr(pick, "sound_scores", too_slow)
    a, b = track(), track(124)
    with pytest.raises(JobTimeoutException):
        pick.pick_by_sound(a, b, build_variants(a, b))


def test_unmatched_tempos_are_left_to_the_rules(track, model_there, monkeypatch):
    monkeypatch.setattr(pick, "sound_scores", None)
    a, b = track(100), track(128)
    plans = build_variants(a, b)
    assert not plans[0].beats_match
    assert pick.pick_by_sound(a, b, plans) is plans


def test_every_plan_is_scored_with_its_own_clips(track, model_there, monkeypatch):
    pytest.importorskip("torch")
    from downbeat.scorer import model

    a, b = track(), track(124)
    rng = np.random.default_rng(0)
    sounds = {t.file: Audio(rng.normal(size=(int(t.duration_s * 8000), 2)) * 0.1, 8000)
              for t in (a, b)}  # fmt: skip
    batches, rows, devices = [], [], []

    def fake_embed(clips, device):
        assert device == "other"
        batches.append(len(clips))
        return clips[:, 5000:5004]  # four samples say which clip this is

    def fake_row(clips, numbers, config):
        rows.append((clips, numbers))
        return np.array([len(rows)], dtype=np.float32)

    monkeypatch.setattr(pick, "decode", sounds.get)
    monkeypatch.setattr(pick, "embed", fake_embed)
    monkeypatch.setattr(pick, "load_muq", lambda device: devices.append(device))
    monkeypatch.setattr(model, "input_row", fake_row)
    monkeypatch.setattr(pick, "load_scorer", lambda path: (lambda x: x[:, 0], {"input": {}}))
    plans = [p for plan in build_variants(a, b) for p in (plan, *similar_plans(a, b, plan))]
    assert pick.sound_scores(a, b, plans, "other") == list(range(1, len(plans) + 1))
    assert devices == ["other"]
    assert max(batches) <= pick.BATCH < len(plans)
    sound_a, sound_b = sounds[a.file], sounds[b.file]
    for plan, (clips, numbers) in zip(plans, rows, strict=True):
        mix = render_transition(sound_a, sound_b, a, b, plan)
        right = {
            "mix": mix_clip(mix, 8000, a, plan),
            "exit": exit_clip(sound_a, a, plan.exit_bar),
            "entry": entry_clip(sound_b, b, plan.entry_bar),
        }
        assert clips.keys() == right.keys()
        for name, clip in right.items():
            assert clips[name] == pytest.approx(clip[5000:5004]), name
        assert numbers == transition_features(a, b, plan)


def test_the_scorer_gets_the_device(track, model_there, monkeypatch):
    devices = []
    monkeypatch.setattr(
        pick, "sound_scores", lambda a, b, plans, device: devices.append(device) or [0] * len(plans)
    )
    a, b = track(), track(124)
    pick.pick_by_sound(a, b, build_variants(a, b), "other")
    assert devices == ["other"]


def test_the_same_mix_is_only_rendered_once(track, model_there, monkeypatch):
    asked = []
    monkeypatch.setattr(
        pick, "sound_scores", lambda a, b, plans, device: asked.extend(plans) or [0.0] * len(plans)
    )
    a, b = track(), track(124)
    pick.pick_by_sound(a, b, build_variants(a, b))
    assert len({pick.key(p) for p in asked}) == len(asked) > 5
    early, late = (plan_at(a, b, "echo_out", 0, 64, 16, lead) for lead in (4, 2))
    assert pick.key(early) != pick.key(late)


KEY = [
    {"number": f"p0{i}", "1": x, "2": y}
    for i, (x, y) in enumerate([("model", "rules"), ("rules", "model"), ("rules", "model")], 1)
]


def sheet(*answers):
    return [{"number": f"p0{i}", "better": x} for i, x in enumerate(answers, 1)]


def test_blind_test_counts_whose_mix_was_better():
    assert blind_test.count_answers(sheet("1", "1", "0"), KEY) == {
        "model": 1, "rules": 1, "equal": 1}  # fmt: skip
    assert blind_test.count_answers(sheet("1", "2", "2 "), KEY)["model"] == 3


@pytest.mark.parametrize(
    "rows, message",
    [
        (sheet("1", "", "2"), "p02: better must be 1, 2 or 0"),
        (sheet("1", "model", "2"), "p02: better must be"),
        (sheet("1", "2"), "keep all rows"),
        ([], "keep all rows"),
        ([{"number;better": f"p0{i};1"} for i in (1, 2, 3)], "keep all rows"),
    ],
)
def test_blind_test_stops_at_a_broken_sheet(rows, message):
    with pytest.raises(SystemExit, match=message):
        blind_test.count_answers(rows, KEY)


@pytest.fixture
def blind(track, tmp_path, model_there, monkeypatch):
    """Four songs, and the mixes that the blind test writes, by file name."""
    songs = [track(bpm=120 + i, file=str(tmp_path / f"{i}.mp3")) for i in range(4)]
    written = {}
    monkeypatch.setattr(
        pick, "sound_scores", lambda a, b, plans, device: [-p.exit_bar for p in plans]
    )
    monkeypatch.setattr(blind_test, "ROOT", tmp_path)
    monkeypatch.setattr(blind_test, "CLIPS", tmp_path / "blind")
    monkeypatch.setattr(blind_test, "RESULT", tmp_path / "result.json")
    monkeypatch.setattr(blind_test, "decode", lambda file: Audio(np.zeros((9, 2)), 100))
    monkeypatch.setattr(blind_test, "render_transition", lambda *args: args[-1])
    monkeypatch.setattr(
        blind_test, "write_mp3", lambda plan, sr, path: written.update({path.stem: plan})
    )
    return songs, written


def test_blind_test_from_clips_to_result(blind):
    songs, written = blind
    blind_test.make_clips(songs, 6)
    key = blind_test.read_csv(blind_test.hidden("key.csv"))
    assert 4 <= len(key) <= 6 and len(written) == 2 * len(key)
    first = [r["1"] for r in key]
    assert abs(first.count("rules") - first.count("model")) <= 1
    used = {(r["a"], r["b"]) for r in key}
    assert not used & {(b, a) for a, b in used}
    for r in key:
        by_owner = {r[i]: written[f"{r['number']}-{i}"] for i in "12"}
        assert by_owner["model"].exit_bar < by_owner["rules"].exit_bar
        assert by_owner["model"].ramps == by_owner["rules"].ramps
    rows = blind_test.read_csv(blind_test.sheet())
    assert set(rows[0]) == {"number", "better", "notes"}
    for row, r in zip(rows, key, strict=True):
        row["better"] = "1" if r["1"] == "model" else "2"
    blind_test.write_csv(blind_test.sheet(), rows)
    blind_test.report()
    result = json.loads(blind_test.RESULT.read_text())
    assert (result["model"], result["rules"]) == (len(key), 0)
    assert result["places"]["different"] == len(key)
    # The same test again gives the same result, but another result never replaces it.
    blind_test.report()
    blind_test.write_csv(blind_test.sheet(), [row | {"better": "0"} for row in rows])
    with pytest.raises(SystemExit, match="another result"):
        blind_test.report()
    assert json.loads(blind_test.RESULT.read_text()) == result


def test_blind_test_stops_when_the_model_fails_and_leaves_no_sheet(blind, monkeypatch):
    songs, _ = blind
    monkeypatch.setattr(pick, "sound_scores", lambda *args: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        blind_test.make_clips(songs, 2)
    assert not blind_test.sheet().exists() and not blind_test.hidden("key.csv").exists()


@pytest.mark.parametrize(
    "save",
    [
        "number,better,notes\np01,1,\np02,2,\n",
        "number,better,notes\np01,,the first\np02,,the second\n",  # answers in the notes
        "number\tbetter\np01\t1\n",
        "",
        None,  # the sheet was renamed
    ],
)
def test_blind_test_never_replaces_a_test(blind, save):
    songs, _ = blind
    blind_test.make_clips(songs, 2)
    if save is None:
        blind_test.sheet().unlink()
    else:
        blind_test.sheet().write_text(save)
    clip = blind_test.CLIPS / "p01-1.mp3"
    clip.touch()
    key = blind_test.hidden("key.csv").read_text()
    with pytest.raises(SystemExit, match="rename that folder"):
        blind_test.make_clips(songs, 1)
    assert clip.exists() and blind_test.hidden("key.csv").read_text() == key
    assert blind_test.sheet().exists() == (save is not None)


@pytest.mark.parametrize("comma, encoding", [(",", "utf-8-sig"), (";", "utf-8")])
def test_blind_report_reads_a_sheet_from_a_spreadsheet(blind, comma, encoding):
    songs, _ = blind
    blind_test.make_clips(songs, 2)
    filled = blind_test.sheet().read_text().replace(",,", ",0,").replace(",", comma)
    blind_test.sheet().write_text(filled, encoding=encoding)
    blind_test.report()
    assert json.loads(blind_test.RESULT.read_text())["equal"] == 2


def test_blind_report_says_how_to_save_a_sheet_it_cannot_read(blind):
    songs, _ = blind
    blind_test.make_clips(songs, 2)
    blind_test.sheet().write_text("number,better,notes\np01,1,по-добре\n", encoding="cp1251")
    with pytest.raises(SystemExit, match="UTF-8"):
        blind_test.report()
