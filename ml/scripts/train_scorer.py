"""Train MixScorer on the training clips and measure how good it is.

It learns from pairs: a good mix and the same mix with one mistake. The good one has to get the
higher score. Both use the same two songs, so the genre can't give the answer away.

Usage (from backend/, after clip_features.py; takes some minutes):
    uv run python ../ml/scripts/train_scorer.py                    # try out: val split only
    uv run python ../ml/scripts/train_scorer.py --config ../ml/configs/other.toml
    uv run python ../ml/scripts/train_scorer.py --compare          # other settings, val split
    uv run python ../ml/scripts/train_scorer.py --final            # once, at the end

--compare trains with every MuQ layer and three sizes of network. It writes settings.csv to the
report folder, to choose the config from.

--final is the only run that looks at the test split. It also trains models without some of the
inputs, without one genre and with less data, and writes
    ml/reports/mixscorer-v1/     two plots, the config and metrics.json
    models/mixscorer/v1/model.pt the run (seed) with the best val result
"""

import argparse
import copy
import json
import tomllib
from collections import Counter
from itertools import product
from pathlib import Path

import numpy as np
import torch
from _common import REPORTS, ROOT, read_csv, write_csv
from clip_features import feature_path
from mistakes import CORRECT, MISTAKES
from scorer_metrics import (
    accuracy,
    any_songs,
    bucket,
    by_mistake,
    first_choice,
    make_pairs,
    rule_scores,
    table,
)
from torch.nn.functional import softplus
from training_clips import SHEET

from downbeat.features.muq import LAYERS
from downbeat.scorer.model import MixScorer, input_row, save_model

CONFIG = ROOT / "ml" / "configs" / "scorer_v1.toml"
REPORT = REPORTS / "mixscorer-v1"
MODEL = ROOT / "models" / "mixscorer" / "v1" / "model.pt"
CLIP_COLUMNS = {"mix": "clip", "exit": "clip_a", "entry": "clip_b"}


# Data


def load_rows(config: dict) -> list[dict]:
    unknown = set(config["mistakes"]) - set(MISTAKES)
    if unknown or not config["mistakes"]:
        raise SystemExit(f"The config needs mistakes from this list: {', '.join(MISTAKES)}")
    if not SHEET.exists():
        raise SystemExit("No training clips yet. Run `make clips` first.")
    rows = [r for r in read_csv(SHEET) if r["kind"] in (CORRECT, *config["mistakes"])]
    versions = Counter(r["group"] for r in rows)
    rows = [r for r in rows if versions[r["group"]] > 1]  # a good mix alone teaches nothing
    songs = {s: {r[c] for r in rows if r["split"] == s for c in ("song_a", "song_b")}
             for s in ("train", "val", "test")}  # fmt: skip
    if songs["train"] & songs["val"] or (songs["train"] | songs["val"]) & songs["test"]:
        raise SystemExit("A song is in two splits, so the results would be too good.")
    return rows


def load_inputs(rows: list[dict], config: dict) -> torch.Tensor:
    wanted = {r[c] for r in rows for c in CLIP_COLUMNS.values()}
    missing = [clip for clip in wanted if not feature_path(clip).exists()]
    if missing:
        raise SystemExit(f"{len(missing)} clips have no embedding. Run `make clip-features` first.")
    inputs = []
    for r in rows:
        clips = {name: np.load(feature_path(r[c])) for name, c in CLIP_COLUMNS.items()}
        numbers = {name: float(r[name]) for name in config["numbers"]}
        inputs.append(input_row(clips, numbers, config))
    return torch.from_numpy(np.stack(inputs))


def pairs_of(rows: list[dict], split: str) -> list[tuple[int, int]]:
    return [p for p in make_pairs(rows) if rows[p[0]]["split"] == split]


def pair_weights(rows: list[dict], pairs: list[tuple[int, int]]) -> torch.Tensor:
    """Every genre counts the same in total, no matter how many pairs it has."""
    sizes = Counter(bucket(rows[good]) for good, _ in pairs)
    weights = [len(pairs) / len(sizes) / sizes[bucket(rows[good])] for good, _ in pairs]
    return torch.tensor(weights, dtype=torch.float32)


# Training


def pair_loss(model: MixScorer, x: torch.Tensor, pairs: torch.Tensor, weights: torch.Tensor):
    """-log of the chance that the good mix wins, if that chance is sigmoid(good - broken)."""
    good, broken = model(x[pairs[:, 0]]), model(x[pairs[:, 1]])
    return (weights * softplus(broken - good)).mean()


def train(x: torch.Tensor, rows: list[dict], train_pairs: list, val_pairs: list, config: dict,
          seed: int) -> tuple[MixScorer, list[dict]]:  # fmt: skip
    """Returns the model from the epoch with the lowest val loss, and the losses."""
    settings = config["training"]
    torch.manual_seed(seed)
    model = MixScorer(x.shape[1], **config["model"])
    model.fit_scale(x[sorted({i for p in train_pairs for i in p})])
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=settings["learning_rate"], weight_decay=settings["weight_decay"]
    )
    weights, val_weights = (pair_weights(rows, p) for p in (train_pairs, val_pairs))
    pairs, val = torch.tensor(train_pairs), torch.tensor(val_pairs)

    history, best, best_weights = [], None, None
    for epoch in range(settings["epochs"]):
        model.train()
        losses = []
        for batch in torch.randperm(len(pairs)).split(settings["batch"]):
            loss = pair_loss(model, x, pairs[batch], weights[batch])
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            losses.append(loss.item() * len(batch))
        model.eval()
        with torch.no_grad():
            val_loss = pair_loss(model, x, val, val_weights).item()
        history.append({"train": sum(losses) / len(pairs), "val": val_loss})
        if best is None or val_loss < history[best]["val"]:
            best, best_weights = epoch, copy.deepcopy(model.state_dict())
        elif epoch - best >= settings["patience"]:
            break
    model.load_state_dict(best_weights)
    return model, history


def score(model: MixScorer, x: torch.Tensor) -> np.ndarray:
    with torch.no_grad():
        return model(x).numpy().round(5)  # so equal inputs have exactly equal scores


def run(rows: list[dict], config: dict, train_pairs: list, val_pairs: list):
    """Train once per seed. Returns the models, their losses and their scores of all rows."""
    x = load_inputs(rows, config["input"])
    results = [train(x, rows, train_pairs, val_pairs, config, s)
               for s in config["training"]["seeds"]]  # fmt: skip
    models, histories = zip(*results, strict=True)
    return models, histories, [score(m, x) for m in models]


# Experiments


def without_inputs(config: dict) -> dict[str, dict]:
    """The same model with some inputs left out, to see what it really uses."""
    changes = {
        "numbers only": {"clips": []},
        "sound only": {"numbers": []},
        "without key and vocal numbers": {
            "numbers": [n for n in config["input"]["numbers"]
                        if n not in ("key_distance", "vocal_overlap")]
        },
        "songs only, not the mix": {"clips": ["exit", "entry"], "numbers": []},
    }  # fmt: skip
    return {name: config | {"input": config["input"] | c} for name, c in changes.items()}


def fewer_mistakes(rows: list[dict], config: dict, split: str) -> dict:
    """The model that only learned from the clearly heard mistakes, tested on all of them."""
    train_pairs, val_pairs = (
        [p for p in pairs_of(rows, s) if rows[p[1]]["kind"] in config["clearly_heard"]]
        for s in ("train", "val")
    )
    _, _, scores = run(rows, config, train_pairs, val_pairs)
    return by_mistake(scores, rows, pairs_of(rows, split))


def some_songs(rows: list[dict], pairs: list, share: float) -> list:
    """A random part of the pairs, with all mixes of the same two songs or none of them."""
    songs = [(rows[good]["song_a"], rows[good]["song_b"]) for good, _ in pairs]
    names = sorted(set(songs))
    np.random.default_rng(0).shuffle(names)
    kept = set(names[: round(share * len(names))])
    return [p for p, s in zip(pairs, songs, strict=True) if s in kept]


def without_genre(rows: list[dict], config: dict, full: list[np.ndarray]) -> dict:
    """Train without any song of one genre, and test on the mixes that have one.

    Less data alone also makes a model worse. So there is a third model, with about as few pairs
    but of all genres.
    """
    results = {}
    train_all, val_all = pairs_of(rows, "train"), pairs_of(rows, "val")
    for genre in sorted({r["genre_b"] for r in rows if r["split"] == "test"}):

        def has_genre(pair, genre=genre):
            return genre in (rows[pair[0]]["genre_a"], rows[pair[0]]["genre_b"])

        train_pairs, val_pairs = ([p for p in pairs if not has_genre(p)]
                                  for pairs in (train_all, val_all))  # fmt: skip
        fewer = some_songs(rows, train_all, len(train_pairs) / len(train_all))
        test_pairs = [p for p in pairs_of(rows, "test") if has_genre(p)]
        _, _, without = run(rows, config, train_pairs, val_pairs)
        _, _, smaller = run(rows, config, fewer, val_all)
        results[genre] = {
            "pairs_to_train": [len(train_all), len(train_pairs), len(fewer)],
            "with it": accuracy(full, rows, test_pairs),
            "without it": accuracy(without, rows, test_pairs),
            "as few pairs of all genres": accuracy(smaller, rows, test_pairs),
        }
    return results


def less_data(rows: list[dict], config: dict) -> dict:
    """Test accuracy with a part of the training song pairs. Would more data help?"""
    results = {}
    for share in (0.1, 0.25, 0.5):
        part = some_songs(rows, pairs_of(rows, "train"), share)
        _, _, scores = run(rows, config, part, pairs_of(rows, "val"))
        result = accuracy(scores, rows, pairs_of(rows, "test"))
        results[f"{share:.0%}"] = {"pairs_to_train": len(part)} | result
    return results


def compare_settings(rows: list[dict], config: dict) -> list[dict]:
    """Val results of every MuQ layer, with one average per clip or parts, and network size."""
    train_pairs, val_pairs = pairs_of(rows, "train"), pairs_of(rows, "val")
    results = []
    for layer, parts, hidden in product(LAYERS, (False, True), ([], [64], [512, 256])):
        changed = config | {
            "input": config["input"] | {"layer": layer, "keep_parts": parts},
            "model": config["model"] | {"hidden": hidden},
        }
        _, histories, scores = run(rows, changed, train_pairs, val_pairs)
        result = {
            "layer": layer,
            "keep_parts": parts,
            "hidden": " ".join(map(str, hidden)) or "none",
            "val_loss": round(float(np.mean([min(e["val"] for e in h) for h in histories])), 4),
            "val_accuracy": accuracy(scores, rows, val_pairs)["accuracy"],
        }
        print(*(f"{name} {value}" for name, value in result.items()), sep=", ", flush=True)
        results.append(result)
    return results


# Output


def print_table(title: str, results: dict) -> None:
    print(f"\n{title}")
    for name, r in results.items():
        low, high = r["interval"]
        print(f"  {name:30} {r['accuracy']:.3f}  ({low:.2f} to {high:.2f}, {r['pairs']} pairs)")


def make_plots(histories: list, tables: dict[str, dict]) -> None:
    """The losses, and the accuracy of every scorer in `tables` for every mistake."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 4))
    for seed, history in enumerate(histories):
        for name, style in (("train", "--"), ("val", "-")):
            ax.plot(range(1, len(history) + 1), [h[name] for h in history], style,
                    color=f"C{seed}", label=f"{name}, run {seed + 1}")  # fmt: skip
    ax.set(xlabel="epoch", ylabel="loss")
    ax.legend()
    fig.savefig(REPORT / "loss.png", dpi=150, bbox_inches="tight")

    names = list(next(iter(tables.values())))
    fig, ax = plt.subplots(figsize=(8, 5))
    height = 0.8 / len(tables)
    for i, (label, results) in enumerate(tables.items()):
        values = np.array([results[n]["accuracy"] for n in names])
        ends = np.array([results[n]["interval"] for n in names]).T
        error = np.abs(ends - values)
        ax.barh(np.arange(len(names)) + i * height, values, height, xerr=error, label=label)
    ax.axvline(0.5, color="black", linewidth=1)
    ax.set(yticks=np.arange(len(names)) + 0.4 - height / 2, yticklabels=names, xlim=(0, 1),
           xlabel="share of pairs where the good mix wins (0.5 is guessing)")  # fmt: skip
    ax.invert_yaxis()
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1), ncols=len(tables))
    fig.savefig(REPORT / "accuracy.png", dpi=150, bbox_inches="tight")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--config", type=Path, default=CONFIG)
    ap.add_argument("--final", action="store_true", help="use the test split and save the model")
    ap.add_argument("--compare", action="store_true", help="try other settings on the val split")
    args = ap.parse_args()
    if (args.final or args.compare) and (REPORT / "metrics.json").exists():
        # Choosing between results on the test split would make them too good.
        raise SystemExit(f"The final run was done. Its report is in {REPORT.relative_to(ROOT)}.")
    config_text = args.config.read_text()
    config = tomllib.loads(config_text)

    rows = load_rows(config)
    if args.compare:
        write_csv(REPORT / "settings.csv", compare_settings(rows, config))
        return
    split = "test" if args.final else "val"
    pairs = {s: pairs_of(rows, s) for s in ("train", "val", "test")}
    print(
        f"{len(pairs['train'])} pairs to train, {len(pairs['val'])} val, {len(pairs['test'])} test"
    )
    rules = by_mistake([rule_scores(rows)], rows, pairs[split])
    models, histories, scores = run(rows, config, pairs["train"], pairs["val"])
    result = table(scores, rows, pairs[split])
    print_table(f"MixScorer, {split} split", result)
    print_table("B0. On the mistakes it can't know about it gets 0.5, see rule_scores()", rules)

    less_input = {}
    for name, changed in without_inputs(config).items():
        _, _, other = run(rows, changed, pairs["train"], pairs["val"])
        less_input[name] = table(other, rows, pairs[split])
        print_table(name, less_input[name])
    heard = fewer_mistakes(rows, config, split)
    print_table(f"Learned only from {' and '.join(config['clearly_heard'])}", heard)
    linear = config | {"model": config["model"] | {"hidden": []}}
    _, _, linear_scores = run(rows, linear, pairs["train"], pairs["val"])
    linear_result = table(linear_scores, rows, pairs[split])
    print_table("Linear model, no hidden layers", linear_result)
    alone = any_songs(scores, rows, split)
    print(f"\nGood against broken mixes of any other songs: {alone}")
    if not args.final:
        return

    best = int(np.argmin([min(h["val"] for h in history) for history in histories]))
    metrics = {
        "config": config,
        "pairs": {s: len(p) for s, p in pairs.items()},
        "MixScorer": result,
        "first_choice": first_choice(scores, pairs["test"]),
        "saved_run": {"seed": config["training"]["seeds"][best]}
        | accuracy([scores[best]], rows, pairs["test"]),
        "any_songs": alone,
        "B0": rules,
        "clearly_heard_only": heard,
        "linear": linear_result,
        "less_input": less_input,
        "without_genre": without_genre(rows, config, scores),
        "less_data": less_data(rows, config),
    }
    save_model(models[best], config, MODEL)
    REPORT.mkdir(parents=True, exist_ok=True)
    kinds = list(rules)
    numbers_only = less_input["numbers only"]
    make_plots(histories, {"MixScorer": {k: result[k] for k in kinds},
                           "numbers only": {k: numbers_only[k] for k in kinds},
                           "B0": rules})  # fmt: skip
    (REPORT / "config.toml").write_text(config_text)
    # Last, because this file means that the final run is done.
    (REPORT / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    print(f"\nSaved {REPORT.relative_to(ROOT)} and {MODEL.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
