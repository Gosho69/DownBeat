"""Song sections (intro, verse, chorus, ...) with All-In-One (Kim & Nam, WASPAA 2023).

The model listens to the four stems and returns sections with a start, an end and a label.
Its boundaries fall a little beside the beat, so each one moves to the nearest bar start of
our own grid. The model also returns a tempo and beats, which we ignore: our grid is the one
that was checked by ear.

The model learned from western pop music. It has no "drop" label, and its boundaries are
more reliable than its labels for club music.
"""

from dataclasses import dataclass
from functools import cache

import numpy as np

MODEL = "harmonix-all"  # 8 models averaged; "harmonix-fold0" is one of them, 8x less work
LABELS = {"inst": "instrumental"}  # the model's short names that we spell out


@dataclass
class Section:
    label: str
    start_s: float
    end_s: float
    first_bar: int  # index into Analysis.bars
    n_bars: int


@cache
def _model(name: str, device: str):
    from allin1_infer.models import load_pretrained_model

    return load_pretrained_model(model_name=name, device=device)


def predict_segments(
    stems: dict[str, np.ndarray], sr: int, device: str = "cpu"
) -> list[tuple[float, float, str]]:
    """The model's own sections as (start, end, label), before moving them to the bars."""
    import torch
    from allin1_infer.postprocessing import postprocess_functional_structure
    from allin1_infer.spectrogram import compute_spectrogram_from_stem_arrays
    from allin1_infer.stems import quantize_stem_to_madmom_mono_int16

    # The model was trained on 16-bit mono stems, so we convert them the same way.
    mono = {n: quantize_stem_to_madmom_mono_int16(torch.from_numpy(s.T)) for n, s in stems.items()}
    spec = compute_spectrogram_from_stem_arrays(mono, sr)
    model = _model(MODEL, device)
    with torch.no_grad():
        output = model(torch.from_numpy(spec)[None].float().to(device))
    segments = postprocess_functional_structure(output, model.cfg)
    return [(float(s.start), float(s.end), s.label) for s in segments]


def snap_to_bars(
    segments: list[tuple[float, float, str]], bars: np.ndarray, duration: float
) -> list[Section]:
    """Sections that start on a bar and cover the whole track without gaps."""
    # "start" and "end" only mark the silence around a song. Give that time to the neighbour.
    named = [s for s in segments if s[2] not in ("start", "end")]
    if not named:
        return []

    # The first section starts with the track. Every other start moves to the nearest bar.
    first_bars = [0] + [int(np.abs(bars - start).argmin()) for start, _, _ in named[1:]]
    sections = []
    for i, (_, _, label) in enumerate(named):
        first = first_bars[i]
        last = first_bars[i + 1] if i + 1 < len(named) else len(bars)
        if last <= first:
            continue  # both ends moved to the same bar, nothing is left
        sections.append(
            Section(
                label=LABELS.get(label, label),
                start_s=float(bars[first]) if sections else 0.0,
                end_s=float(bars[last]) if last < len(bars) else duration,
                first_bar=first,
                n_bars=last - first,
            )
        )
    return sections


def find_sections(
    stems: dict[str, np.ndarray], sr: int, bars: np.ndarray, duration: float
) -> list[Section]:
    return snap_to_bars(predict_segments(stems, sr), bars, duration)
