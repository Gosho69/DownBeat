"""MixScorer: a small neural network that gives a mix a score. Higher is better.

It was trained on pairs with the same two songs, technique and length, so only the order of such
mixes means something. It never learned if a cut is better than a blend. The network gets the
MuQ embeddings of three clips (see features/clips.py) and the numbers of
features/transition.py, all in one row.
"""

from pathlib import Path

import numpy as np
import torch
from torch import nn

from downbeat.features.muq import LAYERS


def input_row(
    embeddings: dict[str, np.ndarray], numbers: dict[str, float], config: dict
) -> np.ndarray:
    """What the network gets for one mix. `embeddings` has "mix", "exit" and "entry"."""
    layer = LAYERS.index(config["layer"])
    row = []
    for name in config["clips"]:
        parts = embeddings[name][layer]
        row.append(parts.ravel() if config["keep_parts"] else parts.mean(axis=0))
    row.append([numbers[name] for name in config["numbers"]])
    return np.concatenate(row).astype(np.float32)


class MixScorer(nn.Module):
    def __init__(self, inputs: int, hidden: list[int], dropout: float):
        super().__init__()
        # Every input is scaled with the average and spread of the training clips.
        self.register_buffer("mean", torch.zeros(inputs))
        self.register_buffer("spread", torch.ones(inputs))
        layers, size = [], inputs
        for n in hidden:
            layers += [nn.Linear(size, n), nn.GELU(), nn.Dropout(dropout)]
            size = n
        self.net = nn.Sequential(*layers, nn.Linear(size, 1))

    def fit_scale(self, x: torch.Tensor) -> None:
        self.mean = x.mean(dim=0)
        spread = x.std(dim=0)
        self.spread = torch.where(spread > 1e-6, spread, 1.0)  # an input that never changes

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net((x - self.mean) / self.spread).squeeze(-1)


def save_model(model: MixScorer, config: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"config": config, "inputs": len(model.mean), "weights": model.state_dict()}, path)


def load_model(path: Path) -> tuple[MixScorer, dict]:
    saved = torch.load(path, map_location="cpu", weights_only=True)
    model = MixScorer(saved["inputs"], **saved["config"]["model"])
    model.load_state_dict(saved["weights"])
    return model.eval(), saved["config"]
