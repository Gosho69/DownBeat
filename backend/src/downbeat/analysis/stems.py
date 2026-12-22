"""Split a track into drums, bass, other and vocals with Demucs (htdemucs).

Sections and vocal detection both need the stems, so we separate once per track. Stems are
kept in memory only: saved as WAV, 400 tracks would need about 65 GB.
"""

from functools import cache

import numpy as np


@cache
def _demucs(device: str):
    """The model and the function that runs it, loaded together and only once.

    all-in-one-infer brings its own copy of Demucs, which replaces the "demucs" package in
    memory. Importing apply_model again for the second track would get that copy, and it
    can't run a model from the original package.
    """
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    return get_model("htdemucs").to(device), apply_model


def separate(samples: np.ndarray, sr: int, device: str = "cpu") -> dict[str, np.ndarray]:
    """Stems by name, each with the same shape as the input: (n, 2) float32."""
    import torch

    model, apply_model = _demucs(device)
    if sr != model.samplerate:
        raise ValueError(f"Demucs needs {model.samplerate} Hz audio, got {sr}")

    # Demucs was trained on audio with mean 0 and standard deviation 1.
    mean, std = samples.mean(), samples.std() + 1e-8
    mix = torch.from_numpy(((samples - mean) / std).T.astype(np.float32))
    # shifts=0: no random time shift, so the same track always gives the same stems.
    with torch.no_grad():
        out = apply_model(model, mix[None], device=device, shifts=0)[0]
    out = out.cpu().numpy() * std + mean
    return {name: stem.T for name, stem in zip(model.sources, out, strict=True)}
