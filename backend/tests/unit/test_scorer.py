"""MixScorer: embeddings, the network, training on pairs, and the numbers of the report."""

import json
from collections import Counter

import numpy as np
import pytest

torch = pytest.importorskip("torch")

import clip_features  # noqa: E402
import scorer_metrics  # noqa: E402
import train_scorer  # noqa: E402
from _common import write_csv  # noqa: E402
from mistakes import CORRECT  # noqa: E402

from downbeat.analysis import save  # noqa: E402
from downbeat.analysis.audio import AudioError  # noqa: E402
from downbeat.features import muq  # noqa: E402
from downbeat.features.clips import LEVEL, MODEL_SR  # noqa: E402
from downbeat.render.files import write_mp3  # noqa: E402
from downbeat.scorer.model import MixScorer, input_row, load_model, save_model  # noqa: E402

torch.set_num_threads(1)  # tiny networks: more threads only wait for each other

CONFIG = {
    "mistakes": ["beats", "key"],
    "clearly_heard": ["beats"],
    "input": {"layer": 9, "clips": ["mix", "exit"], "keep_parts": False, "numbers": ["length_s"]},
    "model": {"hidden": [16], "dropout": 0.2},
    "training": {"learning_rate": 0.01, "weight_decay": 0.01, "batch": 16, "epochs": 30,
                 "patience": 5, "seeds": [0, 1]},
}  # fmt: skip


def make_rows(groups=60, kinds=(CORRECT, "beats", "key")):
    """Groups of one good mix and its broken versions, with two genres and no shared songs."""
    splits = ["train"] * 4 + ["val", "test"]
    return [
        {
            "group": f"g{g}", "kind": kind, "source": "jamendo", "split": splits[g % 6],
            "song_a": f"a{g}", "song_b": f"b{g}", "genre_a": "pop" if g % 5 else "edm",
            "genre_b": "pop" if g % 5 else "edm", "clip": f"{g}-{kind}", "clip_a": f"{g}-a",
            "clip_b": f"{g}-b", "length_s": 8.0,
        }
        for g in range(groups)
        for kind in kinds
    ]  # fmt: skip


def test_embeddings_are_averages_over_parts(monkeypatch):
    class FakeMuq:
        def __call__(self, sound):
            times = torch.arange(500.0)[None, :, None].expand(len(sound), 500, muq.SIZE)
            hidden = [times + 1000 * layer for layer in range(13)]
            return type("Output", (), {"hidden_states": hidden})

    monkeypatch.setattr(muq, "load_muq", lambda device: FakeMuq())
    got = muq.embed(np.zeros((2, 20 * MODEL_SR)), "cpu")
    assert got.shape == (2, len(muq.LAYERS), 4, muq.SIZE)
    # 125 times in a part: 0 to 124 have the average 62.
    assert got[1, 0, :, 0].tolist() == [3000 + 62 + 125 * i for i in range(4)]
    assert got[0, 3, 0, 5] == 12062


def test_input_row_takes_the_layer_clips_and_numbers_of_the_config():
    clips = {
        name: np.stack([np.full((parts, 3), 10 * i + layer) for layer in range(4)])
        for i, (name, parts) in enumerate((("mix", 4), ("exit", 2), ("entry", 2)))
    }
    numbers = {"length_s": 7.0, "tempo_gap": 0.5}
    row = input_row(clips, numbers, CONFIG["input"])
    assert row.tolist() == [2, 2, 2, 12, 12, 12, 7]
    row = input_row(clips, numbers, CONFIG["input"] | {"keep_parts": True, "numbers": []})
    assert len(row) == (4 + 2) * 3


def test_a_saved_model_gives_the_same_scores(tmp_path):
    x = torch.randn(20, 5) * 7 + 3
    model = MixScorer(5, **CONFIG["model"])
    model.fit_scale(x)
    save_model(model.eval(), CONFIG, tmp_path / "v1" / "model.pt")
    loaded, config = load_model(tmp_path / "v1" / "model.pt")
    assert config == CONFIG
    assert torch.equal(loaded(x), model(x))


def test_scale_survives_an_input_that_never_changes():
    x = torch.randn(20, 3)
    x[:, 1] = 4.0
    model = MixScorer(3, [4], 0.0)
    model.fit_scale(x)
    assert model(x).isfinite().all()


def test_wins_count_ties_as_half():
    scores = np.array([2.0, 1.0, 2.0, 3.0])
    assert scorer_metrics.wins(scores, [(0, 1), (0, 2), (0, 3)]).tolist() == [1, 0.5, 0]


def test_first_choice_shares_ties():
    pairs = [(0, 1), (0, 2), (3, 4)]
    result = scorer_metrics.first_choice([np.array([1, 1, 0, 1, 2])], pairs)
    assert result["hit_at_1"] == 0.25  # half a hit of two
    assert result["guessing"] == pytest.approx((1 / 3 + 1 / 2) / 2, abs=0.001)


def test_interval_is_wider_when_mixes_share_their_songs():
    values = np.array([0.0, 1.0] * 20).repeat(5)
    pairs = [(0, i) for i in range(200)]
    widths = []
    for songs in (200, 40):
        rows = [{"song_a": f"a{i * songs // 200}", "song_b": f"b{i}"} for i in range(200)]
        low, high = scorer_metrics.interval(values, rows, pairs)
        assert low < 0.5 < high
        widths.append(high - low)
    assert widths[1] > 1.2 * widths[0]


def test_table_has_every_mistake_and_genre():
    rows = make_rows(groups=12)
    pairs = scorer_metrics.make_pairs(rows)
    # Always right about shifted beats, always wrong about keys.
    score = np.array([{CORRECT: 1, "beats": 0, "key": 2}[r["kind"]] for r in rows], float)
    result = scorer_metrics.table([score, score], rows, pairs)
    assert set(result) == {"all", "beats", "key", "genre edm", "genre pop"}
    assert [result[k]["accuracy"] for k in ("all", "beats", "key")] == [0.5, 1, 0]
    assert result["beats"]["pairs"] == 12
    dj = [r | {"source": "mixotic"} for r in rows]
    assert "genre mixotic" in scorer_metrics.table([score], dj, pairs)


def test_a_good_mix_can_win_its_pair_and_lose_to_other_songs():
    rows = make_rows(12, (CORRECT, "beats"))
    # Every song pair has its own level, and the good mix is only a little above the broken one.
    score = np.array([10.0 * i - (i % 2) * 11 for i in range(24)])
    pairs = scorer_metrics.make_pairs(rows)
    assert scorer_metrics.wins(score, pairs).mean() == 1
    test = [i for i, r in enumerate(rows) if r["split"] == "test"]
    g1, b1, g2, b2 = score[test]
    expected = np.mean([g1 > b1, g1 > b2, g2 > b1, g2 > b2])
    assert scorer_metrics.any_songs([score], rows, "test") == {"beats": expected}
    assert expected < 1


def test_every_genre_weighs_the_same():
    rows = make_rows()
    pairs = train_scorer.pairs_of(rows, "train")
    weights = train_scorer.pair_weights(rows, pairs)
    edm = torch.tensor([rows[good]["genre_b"] == "edm" for good, _ in pairs])
    assert weights[edm].sum() == pytest.approx(weights[~edm].sum().item())
    assert weights.mean() == pytest.approx(1)


def test_training_learns_a_difference_hidden_under_the_songs():
    rows = make_rows()
    rng = np.random.default_rng(0)
    songs = rng.normal(size=(60, 8)).repeat(3, axis=0)
    good = np.array([r["kind"] == CORRECT for r in rows], float)
    x = songs * 3 + good[:, None] * np.eye(8)[2] + rng.normal(size=(180, 8)) * 0.1
    x = torch.tensor(x, dtype=torch.float32)
    pairs = [train_scorer.pairs_of(rows, s) for s in ("train", "val", "test")]
    model, _ = train_scorer.train(x, rows, *pairs[:2], CONFIG, seed=0)
    assert scorer_metrics.wins(train_scorer.score(model, x), pairs[2]).mean() > 0.9
    again, _ = train_scorer.train(x, rows, *pairs[:2], CONFIG, seed=0)
    assert torch.equal(model(x), again(x))


def test_training_stops_early_and_keeps_the_best_epoch():
    rows = make_rows()
    # Noise only, so the val loss goes up again while the training pairs are learned by heart.
    x = torch.tensor(np.random.default_rng(0).normal(size=(180, 50)), dtype=torch.float32)
    pairs = [train_scorer.pairs_of(rows, s) for s in ("train", "val")]
    model, history = train_scorer.train(x, rows, *pairs, CONFIG, seed=0)
    losses = [h["val"] for h in history]
    assert len(losses) == losses.index(min(losses)) + 1 + CONFIG["training"]["patience"] < 30
    weights = train_scorer.pair_weights(rows, pairs[1])
    loss = train_scorer.pair_loss(model, x, torch.tensor(pairs[1]), weights)
    assert loss.item() == pytest.approx(min(losses), abs=1e-5)


def test_some_songs_keeps_all_mixes_of_a_song_pair():
    rows = make_rows()
    pairs = train_scorer.pairs_of(rows, "train")
    part = train_scorer.some_songs(rows, pairs, 0.25)
    assert len(part) == len(pairs) / 4
    assert set(Counter(good for good, _ in part).values()) == {2}


def test_rows_leave_out_mistakes_and_reject_a_song_in_two_splits(tmp_path, monkeypatch):
    sheet = tmp_path / "clips.csv"
    monkeypatch.setattr(train_scorer, "SHEET", sheet)
    rows = make_rows(6, (CORRECT, "beats", "phrase")) + make_rows(1, (CORRECT, "phrase"))[:1]
    rows[-1]["group"] = "alone"
    write_csv(sheet, rows)
    kept = train_scorer.load_rows(CONFIG)
    assert {r["kind"] for r in kept} == {CORRECT, "beats"}
    assert "alone" not in {r["group"] for r in kept}
    for one, other in (("train", "val"), ("train", "test"), ("val", "test")):
        leak = make_rows(2)
        for r in leak:
            r["split"] = one if r["group"] == "g0" else other
            r["song_a"] = "a0" if r["group"] == "g0" else "b0"
        write_csv(sheet, leak)
        with pytest.raises(SystemExit, match="two splits"):
            train_scorer.load_rows(CONFIG)


def test_settings_are_compared_on_the_val_split_only(monkeypatch):
    rows = make_rows()
    good = np.array([r["kind"] == CORRECT for r in rows], float)
    seen = []

    def fake_run(rows, config, train_pairs, val_pairs):
        seen.append(val_pairs)
        layer = config["input"]["layer"]
        return None, [[{"val": 1 / layer}, {"val": 9}]], [good if layer == 12 else -good]

    monkeypatch.setattr(train_scorer, "run", fake_run)
    results = train_scorer.compare_settings(rows, CONFIG)
    assert len(results) == 4 * 2 * 3
    assert all({rows[i]["split"] for p in pairs for i in p} == {"val"} for pairs in seen)
    assert {(r["layer"], r["val_accuracy"]) for r in results} == {(3, 0), (6, 0), (9, 0), (12, 1)}
    assert results[-1]["val_loss"] == round(1 / 12, 4)


def test_the_whole_final_run(tmp_path, monkeypatch, capsys):
    # One val group less, so the val and the test split have a different number of pairs.
    rows = [r for r in make_rows(120) if r["group"] != "g4"]
    write_csv(tmp_path / "clips.csv", rows)
    rng = np.random.default_rng(0)
    for r in rows:
        for name, parts in (("clip", 4), ("clip_a", 2), ("clip_b", 2)):
            sound = rng.normal(size=(len(muq.LAYERS), parts, 8))
            sound[..., 0] = {"clip": 0, "clip_a": 1, "clip_b": 2}[name]
            if name == "clip" and r["kind"] == CORRECT:
                sound += 1
            clip_features.save(tmp_path / f"{r[name]}.npy", sound)
    config = tmp_path / "config.toml"
    config.write_text(
        train_scorer.CONFIG.read_text()
        .replace("hidden = [512, 256]", "hidden = [16]")
        .replace('"tempo", "downbeat"]\n\n', '"beats"]\n\n')
        .replace('"tempo_gap", "half_double", "vocal_overlap", "length_beats", ', "")
        .replace(', "key_distance", "downbeat_error"', "")
    )
    for name, value in (("SHEET", tmp_path / "clips.csv"), ("REPORT", tmp_path / "report"),
                        ("MODEL", tmp_path / "model.pt"), ("ROOT", tmp_path),
                        ("feature_path", lambda clip: tmp_path / f"{clip}.npy"),
                        ("rule_scores", lambda rows: np.zeros(len(rows)))):  # fmt: skip
        monkeypatch.setattr(train_scorer, name, value)
    trained = []
    train = train_scorer.train

    def watched(x, rows, train_pairs, val_pairs, config, seed):
        model, history = train(x, rows, train_pairs, val_pairs, config, seed)
        trained.append((train_pairs, val_pairs, min(h["val"] for h in history)))
        return model, history

    monkeypatch.setattr(train_scorer, "train", watched)
    monkeypatch.setattr("sys.argv", ["train_scorer.py", "--config", str(config)])
    train_scorer.main()
    printed = capsys.readouterr().out
    assert "38 pairs)" in printed and "40 pairs)" not in printed  # only the val split
    trained.clear()
    monkeypatch.setattr("sys.argv", ["train_scorer.py", "--final", "--config", str(config)])
    train_scorer.main()
    metrics = json.loads((tmp_path / "report" / "metrics.json").read_text())
    for train_pairs, val_pairs, _ in trained:
        assert {rows[i]["split"] for p in train_pairs for i in p} == {"train"}
        assert {rows[i]["split"] for p in val_pairs for i in p} == {"val"}
    assert metrics["saved_run"]["seed"] == np.argmin([loss for *_, loss in trained[:3]])
    learned = [{rows[broken]["kind"] for _, broken in pairs} for pairs, *_ in trained]
    assert learned.count({"beats"}) == 3  # the model of the clearly heard mistakes
    result = metrics["MixScorer"]
    assert result["all"]["accuracy"] > 0.8
    assert result["all"]["pairs"] == len(train_scorer.pairs_of(rows, "test")) == 40
    assert set(metrics["B0"]) == {"beats", "key"} and metrics["B0"]["key"]["accuracy"] == 0.5
    assert metrics["clearly_heard_only"]["beats"]["accuracy"] > 0.8
    assert metrics["linear"]["all"]["accuracy"] > 0.8
    assert metrics["any_songs"]["key"] > 0.8
    assert 0.3 < metrics["less_input"]["songs only, not the mix"]["all"]["accuracy"] < 0.7
    total, without_pop, fewer = metrics["without_genre"]["pop"]["pairs_to_train"]
    assert (total, without_pop) == (160, 32) and fewer == 32
    assert [r["pairs_to_train"] for r in metrics["less_data"].values()] == [16, 40, 80]
    assert (tmp_path / "report" / "accuracy.png").exists()
    model, config = load_model(tmp_path / "model.pt")
    assert config["input"]["layer"] == 9
    x = train_scorer.load_inputs(rows, config["input"])
    assert x[1, 0] == 0 and x[1, 8] == 1 and x[1, 16] == 2  # the mix, A, B
    saved = scorer_metrics.accuracy([train_scorer.score(model, x)], rows,
                                    train_scorer.pairs_of(rows, "test"))  # fmt: skip
    assert saved["accuracy"] == metrics["saved_run"]["accuracy"]
    with pytest.raises(SystemExit, match="was done"):
        train_scorer.main()


def test_b0_only_sees_what_is_in_the_plan(track, tmp_path, monkeypatch):
    monkeypatch.setattr(scorer_metrics, "OUT", tmp_path)
    for name, changes in (("1", {}), ("2", {"bpm": 124.0})):
        save(track(**changes), tmp_path / f"{name}.json")
    row = {
        "source": "jamendo", "song_a": "1", "song_b": "2", "technique": "eq_blend",
        "exit_bar": "64", "entry_bar": "0", "length_bars": "16", "lead_bars": "0",
        "semitones_a": "0", "semitones_b": "0", "b_shift_s": "0",
    }  # fmt: skip
    good, beats, key = scorer_metrics.rule_scores(
        [row, row | {"b_shift_s": "0.2"}, row | {"semitones_b": "1"}]
    )
    assert good == beats > key


def test_clips_are_read_at_their_exact_length(tmp_path):
    sound = np.sin(np.arange(10 * MODEL_SR) * 0.1).astype(np.float32) * 0.3
    write_mp3(sound, MODEL_SR, tmp_path / "x.mp3", "96k")
    clip = clip_features.read_clip(tmp_path / "x.mp3", 10.0)
    assert clip.shape == (10 * MODEL_SR,)
    assert np.corrcoef(clip, sound)[0, 1] > 0.99
    assert np.sqrt(np.mean(clip**2)) == pytest.approx(LEVEL, rel=0.001)  # as in the app
    with pytest.raises(AudioError, match="wrong length"):
        clip_features.read_clip(tmp_path / "x.mp3", 20.0)


def test_extraction_goes_on_after_a_stop_and_a_bad_clip(tmp_path, monkeypatch):
    rows = [{"clip": f"m{i}", "clip_a": f"a{i}", "clip_b": "b"} for i in range(3)]
    write_csv(tmp_path / "clips.csv", rows)
    tones = {"m0": 0.01, "m1": 0.02, "m2": 0.03, "a0": 0.04, "a1": 0.05, "a2": 0.06, "b": 0.07}
    for name, step in tones.items():
        seconds = 20 if name[0] == "m" else 10
        write_mp3(np.sin(np.arange(seconds * MODEL_SR) * step), MODEL_SR, tmp_path / f"{name}.mp3")
    (tmp_path / "a1.mp3").write_bytes(b"")

    def fake_embed(clips, device):
        batches.append(len(clips))
        if len(batches) == stop_at:
            raise KeyboardInterrupt
        # How often a tone crosses zero says which clip this is.
        crossings = (np.diff(np.sign(clips), axis=1) != 0).mean(axis=1)
        return np.ones((len(clips), 4, 2, 8)) * crossings[:, None, None, None] * np.pi

    monkeypatch.setattr(clip_features, "SHEET", tmp_path / "clips.csv")
    monkeypatch.setattr(clip_features, "FEATURES", tmp_path / "features")
    monkeypatch.setattr(clip_features, "embed", fake_embed)
    monkeypatch.setattr(
        "sys.argv", ["x", "--clips", str(tmp_path), "--device", "cpu", "--batch", "2"]
    )
    batches, stop_at = [], 2
    with pytest.raises(KeyboardInterrupt):
        clip_features.main()
    assert len(list((tmp_path / "features").iterdir())) == 2
    batches, stop_at = [], 0
    with pytest.raises(SystemExit, match="1 bad clips"):
        clip_features.main()
    assert sum(batches) == 4  # not the two that were done, and not the bad one
    for name, step in tones.items():
        if name != "a1":
            assert np.load(tmp_path / "features" / f"{name}.npy").max() == pytest.approx(
                step, rel=0.05
            )
    (tmp_path / "a1.mp3").unlink()
    with pytest.raises(SystemExit, match="1 clips are not in"):
        clip_features.main()


def test_a_gpu_with_wrong_numbers_is_refused(monkeypatch):
    off = {"cpu": 0.0, "good": 0.001, "bad": 0.5}

    def fake_embed(clips, device):
        result = np.ones((1, 4, 2, muq.SIZE))
        result[..., ::2] += off[device]
        return result

    monkeypatch.setattr(clip_features, "embed", fake_embed)
    clip_features.check_device(np.zeros(MODEL_SR), "good")
    with pytest.raises(SystemExit, match="other numbers"):
        clip_features.check_device(np.zeros(MODEL_SR), "bad")


def test_a_value_too_large_for_the_file_is_an_error(tmp_path):
    with pytest.raises(RuntimeError, match="too large"), np.errstate(over="ignore"):
        clip_features.save(tmp_path / "x.npy", np.array([1.0, 70000.0]))
    assert not (tmp_path / "x.npy").exists()
