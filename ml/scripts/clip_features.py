"""Turn the training clips into MuQ embeddings, the slow step before training.

Reads training_clips.csv and data/clips/ (from training_clips.py) and writes one small file per
clip, data/features/muq/<clip>.npy. Finished clips are skipped, so the run can be stopped and
started again.

Usage (from backend/):
    uv run python ../ml/scripts/clip_features.py
    uv run python ../ml/scripts/clip_features.py --clips /other/copy/data/clips
"""

import argparse
import time
from pathlib import Path

import numpy as np
from _common import DATA, read_csv
from scipy.signal import resample_poly
from training_clips import CLIPS, SHEET

from downbeat.analysis.audio import AudioError, decode
from downbeat.analysis.beats import default_device
from downbeat.features.clips import MIX_S, MODEL_SR, SONG_S, at_level
from downbeat.features.muq import SIZE, embed, load_muq

FEATURES = DATA / "features" / "muq"
SAME = 0.999  # how alike the embeddings of the GPU and the CPU must be, 1 is identical


def feature_path(clip: str) -> Path:
    return FEATURES / f"{clip}.npy"


def read_clip(path: Path, seconds: float) -> np.ndarray:
    audio = decode(path)
    samples = resample_poly(audio.mono, MODEL_SR, audio.sr).astype(np.float32)
    clip = np.zeros(round(seconds * MODEL_SR), np.float32)  # an MP3 can be some samples off
    if abs(len(samples) - len(clip)) > MODEL_SR / 10:
        raise AudioError(f"wrong length: {path.name}")
    clip[: len(samples)] = samples[: len(clip)]
    return at_level(clip)  # the MP3 is a bit quieter than the clip was


def check_device(clip: np.ndarray, device: str) -> None:
    """A GPU can give wrong numbers without an error, so compare it with the CPU once."""
    x, y = (embed(clip[None], d).reshape(-1, SIZE) for d in (device, "cpu"))
    alike = (x * y).sum(axis=1) / np.linalg.norm(x, axis=1) / np.linalg.norm(y, axis=1)
    print(f"{device} against cpu: at least {alike.min():.5f} alike")
    if alike.min() < SAME:
        raise SystemExit(f"MuQ gives other numbers on {device}. Use --device cpu.")
    load_muq.cache_clear()  # the one on the CPU isn't needed any more


def save(path: Path, embedding: np.ndarray) -> None:
    small = embedding.astype(np.float16)
    if not np.isfinite(small).all():
        raise RuntimeError(f"{path.name}: a value is too large for float16")
    tmp = path.with_suffix(".tmp")  # rename at the end, so there is never half a file
    with tmp.open("wb") as f:
        np.save(f, small)
    tmp.replace(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--clips", type=Path, default=CLIPS, help="folder with the MP3s")
    ap.add_argument("--device", default=default_device())
    ap.add_argument("--batch", type=int, default=8)
    args = ap.parse_args()

    if not SHEET.exists():
        raise SystemExit("No training clips yet. Run `make clips` first.")
    rows = read_csv(SHEET)
    wanted = {r["clip"]: MIX_S for r in rows}
    wanted |= {r[c]: SONG_S for r in rows for c in ("clip_a", "clip_b")}
    todo = [c for c in sorted(wanted) if not feature_path(c).exists()]
    print(f"{len(wanted)} clips, {len(todo)} to do on {args.device}")
    if not todo:
        return
    missing = [c for c in todo if not (args.clips / f"{c}.mp3").exists()]
    if missing:
        raise SystemExit(f"{len(missing)} clips are not in {args.clips}. Run `make clips` first.")
    FEATURES.mkdir(parents=True, exist_ok=True)
    if args.device != "cpu":
        check_device(read_clip(args.clips / f"{todo[0]}.mp3", wanted[todo[0]]), args.device)

    started, seconds_done, bad = time.monotonic(), 0.0, []
    seconds_total = sum(wanted[c] for c in todo)
    for length in (MIX_S, SONG_S):  # a batch needs clips of one length
        same = [c for c in todo if wanted[c] == length]
        for i in range(0, len(same), args.batch):
            clips = {}
            for name in same[i : i + args.batch]:
                try:
                    clips[name] = read_clip(args.clips / f"{name}.mp3", length)
                except AudioError as e:  # one bad file must not stop a long run
                    bad.append(name)
                    print(f"  {e}")
            if clips:
                embeddings = embed(np.stack(list(clips.values())), args.device)
                for name, embedding in zip(clips, embeddings, strict=True):
                    save(feature_path(name), embedding)
            seconds_done += length * len(same[i : i + args.batch])
            if i // args.batch % 20 == 0:
                spent = (time.monotonic() - started) / 60
                left = spent / seconds_done * (seconds_total - seconds_done)
                print(f"{seconds_done / seconds_total:4.0%}, about {left:.0f} min left", flush=True)
    print(f"Done in {(time.monotonic() - started) / 60:.0f} min")
    if bad:
        raise SystemExit(f"{len(bad)} bad clips: delete these MP3s, run `make clips`, then this.")


if __name__ == "__main__":
    main()
