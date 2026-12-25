"""MuQ embeddings: a clip of sound as rows of 1024 numbers that describe how it sounds.

MuQ is a pretrained model for music. We don't train it. MixScorer gets the average of its output
over parts of a clip. Training and the app must both use embed().
"""

from functools import cache

import numpy as np

from downbeat.analysis.beats import default_device
from downbeat.features.clips import MODEL_SR

# After a change here or in clips.py, delete data/features/ and train again.
MODEL = "OpenMuQ/MuQ-large-msd-iter"
REVISION = "0562a57814f6f8bbd9fdea0a25921a2fce1a841a"  # so an update can't change the numbers
LAYERS = (3, 6, 9, 12)  # of 12. Which one MixScorer uses is in its config
PART_S = 5.0
SIZE = 1024


@cache
def load_muq(device: str):
    from muq import MuQ

    return MuQ.from_pretrained(MODEL, revision=REVISION).to(device).eval()


def embed(clips: np.ndarray, device: str | None = None) -> np.ndarray:
    """Clips of one length, shape (clips, samples), to (clips, layers, parts, 1024)."""
    import torch

    device = device or default_device()
    parts = round(clips.shape[1] / MODEL_SR / PART_S)
    with torch.inference_mode():
        sound = torch.from_numpy(clips.astype(np.float32)).to(device)
        hidden = load_muq(device)(sound).hidden_states  # per layer: clips, times, 1024
        layers = torch.stack([hidden[i] for i in LAYERS], dim=1)
        means = [part.mean(dim=2) for part in layers.tensor_split(parts, dim=2)]
        result = torch.stack(means, dim=2).cpu().numpy()
    if not np.isfinite(result).all():
        raise RuntimeError(f"MuQ gave values that aren't numbers on {device}")
    return result
