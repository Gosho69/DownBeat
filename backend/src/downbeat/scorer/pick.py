"""Lets MixScorer choose where the five mixes start, by listening to them.

This is off, because a listening test did not show that it helps (see the README). To turn it on,
set USE_MIXSCORER=true in .env.

The rules choose the five mixes: which techniques and lengths, and roughly where. For each one we
render up to three more mixes with the same moves on the mixer that start somewhere else. The
rules must find them nearly as good, and no worse for the vocals. MixScorer hears all of them, and
the one with the highest score is used.

It was trained to tell a good mix from the same mix with a mistake, so it only compares mixes with
the same moves, and only of songs whose beats match. If the beats don't match the rules decide
alone. In most training pairs both mixes started at the same bars, so its test result doesn't show
that it finds better places. ml/scripts/blind_test.py checks that by ear.
"""

import copy
import logging
from functools import cache
from pathlib import Path

import numpy as np
from rq.timeouts import JobTimeoutException

from downbeat.analysis import Analysis
from downbeat.analysis.audio import decode
from downbeat.analysis.beats import default_device
from downbeat.core.settings import settings
from downbeat.features.clips import entry_clip, exit_clip, mix_clip
from downbeat.features.muq import embed, load_muq
from downbeat.features.transition import transition_features
from downbeat.mixing.plan import MixPlan, Reason
from downbeat.mixing.tutorial import write_tutorial
from downbeat.mixing.variants import similar_plans, within_limits
from downbeat.render.transition import render_transition

log = logging.getLogger(__name__)

NAME = "mixscorer-v1"
BATCH = 8  # clips that MuQ gets at once


def model_path() -> Path:
    return settings.models_dir / "mixscorer" / "v1" / "model.pt"


@cache
def load_scorer(path: Path):
    from downbeat.scorer.model import load_model

    return load_model(path)


def warm_up() -> None:
    """Load the models before the first mix. MuQ is 1.3 GB, and a mix may not wait for that long."""
    if not settings.use_mixscorer or not model_path().exists():
        return
    try:
        load_scorer(model_path())
        load_muq(default_device())
    except Exception:  # the worker can still make mixes with the rules
        log.exception("MixScorer can't be loaded")


def pick_by_sound(
    a: Analysis, b: Analysis, plans: list[MixPlan], device: str | None = None
) -> list[MixPlan]:
    """The same number of plans, some of them moved to where MixScorer likes them better.

    If it is off or has no model file, or if anything goes wrong with it, the rules' plans stay.
    """
    if not settings.use_mixscorer:
        return plans
    if not model_path().exists():
        log.warning("No model in %s, so the rules decide alone", model_path())
        return plans
    if not all(plan.beats_match for plan in plans):
        return plans
    try:
        return compare_places(a, b, plans, device)
    except JobTimeoutException:  # the worker stops the whole mix, not only this step
        raise
    except Exception:  # a mix without the model is better than no mix
        log.exception("MixScorer failed, so the rules decide alone")
        return plans


def compare_places(
    a: Analysis, b: Analysis, plans: list[MixPlan], device: str | None = None
) -> list[MixPlan]:
    groups = [[copy.copy(plan), *similar_plans(a, b, plan)] for plan in plans]
    # Two of the five can have the same moves, so the same mix can be in two groups.
    different = {key(plan): plan for group in groups for plan in group}
    points = sound_scores(a, b, list(different.values()), device)
    scores = dict(zip(different, points, strict=True))
    return choose(a, b, groups, scores)


def key(plan: MixPlan) -> tuple:
    """Two plans of the same songs with the same key sound the same."""
    return plan.technique, plan.length_bars, plan.lead_bars, plan.exit_bar, plan.entry_bar


def sound_scores(
    a: Analysis, b: Analysis, plans: list[MixPlan], device: str | None = None
) -> list[float]:
    """MixScorer's score of every plan. Only good for comparing plans with the same moves."""
    import torch

    from downbeat.scorer.model import input_row

    model, config = load_scorer(model_path())
    device = device or default_device()
    load_muq(device)  # first, so a missing MuQ shows before the slow part
    audio_a, audio_b = decode(a.file), decode(b.file)
    mixes = {
        i: mix_clip(render_transition(audio_a, audio_b, a, b, plan), audio_a.sr, a, plan)
        for i, plan in enumerate(plans)
    }
    exits = {plan.exit_bar: exit_clip(audio_a, a, plan.exit_bar) for plan in plans}
    entries = {plan.entry_bar: entry_clip(audio_b, b, plan.entry_bar) for plan in plans}
    mixes, exits, entries = (embed_all(clips, device) for clips in (mixes, exits, entries))
    rows = []
    for i, plan in enumerate(plans):
        clips = {"mix": mixes[i], "exit": exits[plan.exit_bar], "entry": entries[plan.entry_bar]}
        rows.append(input_row(clips, transition_features(a, b, plan), config["input"]))
    with torch.inference_mode():
        return model(torch.from_numpy(np.stack(rows))).tolist()


def embed_all(clips: dict[int, np.ndarray], device: str) -> dict[int, np.ndarray]:
    names = list(clips)
    found = {}
    for i in range(0, len(names), BATCH):
        batch = names[i : i + BATCH]
        found |= zip(batch, embed(np.stack([clips[name] for name in batch]), device), strict=True)
    return found


def choose(a: Analysis, b: Analysis, groups: list[list[MixPlan]], scores: dict) -> list[MixPlan]:
    """The best plan of every group. The first plan in a group is the one of the rules."""
    chosen = [group[0] for group in groups]
    for i, group in enumerate(groups):
        others = chosen[:i] + chosen[i + 1 :]
        # The five must stay different enough from each other.
        allowed = [group[0], *(plan for plan in group[1:] if within_limits([*others, plan]))]
        if len(allowed) == 1:
            continue
        plan = chosen[i] = max(allowed, key=lambda plan: scores[key(plan)])
        plan.scored_by = NAME
        text = f"MixScorer compared {len(allowed)} places for this mix and liked this one best."
        plan.reasons = [*plan.reasons, Reason("sound", 1.0, text)]
        if plan is not group[0]:
            plan.tutorial = write_tutorial(a, b, plan)
    return sorted(chosen, key=lambda plan: -plan.score)
