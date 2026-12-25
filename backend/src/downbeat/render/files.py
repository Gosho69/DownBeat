"""Writes mixes to disk: the MP3, the steps to perform it, and the plan."""

import json
import subprocess
from pathlib import Path

import numpy as np

from downbeat.analysis import Analysis
from downbeat.analysis.audio import decode
from downbeat.mixing.plan import MixPlan
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.render.transition import render_transition


def write_mp3(samples: np.ndarray, sr: int, path: Path, bitrate: str = "192k") -> None:
    channels = 1 if samples.ndim == 1 else samples.shape[1]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.mp3")  # rename at the end, so there is never half a file
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr),
         "-ac", str(channels), "-i", "pipe:0", "-b:a", bitrate, str(tmp)],
        input=samples.astype(np.float32).tobytes(), check=True,
    )  # fmt: skip
    tmp.replace(path)


def as_text(plan: MixPlan) -> str:
    """The plan for people: score, reasons and numbered steps."""
    lines = [f"{TECHNIQUES[plan.technique].name} ({plan.difficulty}), score {plan.score:.2f}"]
    lines += ["", "Why this mix"]
    lines += [f"- {r.text}" for r in plan.reasons]
    lines += ["", "How to do it on the DDJ-FLX4"]
    lines += [f"{i}. {step}" for i, step in enumerate(plan.tutorial, 1)]
    return "\n".join(lines) + "\n"


def write_variants(a: Analysis, b: Analysis, plans: list[MixPlan], folder: Path) -> list[Path]:
    """One MP3 and one text file per plan, and all plans in plans.json. Returns the MP3s."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in [*folder.glob("[0-9]-*.mp3"), *folder.glob("[0-9]-*.txt")]:
        old.unlink()  # from an earlier run, which may have picked other techniques
    audio_a, audio_b = decode(a.file), decode(b.file)
    paths = []
    for i, plan in enumerate(plans, 1):
        path = folder / f"{i}-{plan.technique}.mp3"
        clip = render_transition(audio_a, audio_b, a, b, plan)
        write_mp3(clip, audio_a.sr, path)
        path.with_suffix(".txt").write_text(as_text(plan))
        paths.append(path)
    (folder / "plans.json").write_text(json.dumps([p.to_dict() for p in plans], indent=1))
    return paths
