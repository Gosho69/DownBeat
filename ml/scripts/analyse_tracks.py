"""Analyse the training tracks into data/analysis/. Jamendo tracks also get a preview.

--count picks Jamendo tracks from the train split, the same number from each genre group,
with a fixed random seed so the same tracks come back every run. --mixotic takes the tracks
behind the trusted DJ transitions, which are nearly all techno and house. Tracks that already
have a JSON file are skipped, so the run can be stopped and started again.

Usage (from backend/):
    uv run python ../ml/scripts/analyse_tracks.py --count 10     # 2 per genre group
    uv run python ../ml/scripts/analyse_tracks.py --all          # every downloaded Jamendo track
    uv run python ../ml/scripts/analyse_tracks.py --mixotic      # the Mixotic tracks we train on
"""

import argparse
import json
import random
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from _common import DATA, MANIFESTS, ROOT, read_csv

from downbeat.analysis import (
    ANALYSIS_VERSION,
    MIN_AGREEMENT,
    AudioError,
    analyse,
    load,
    save,
)
from downbeat.analysis.preview import make_preview

OUT = DATA / "analysis" / "jamendo"
PREVIEWS = DATA / "previews" / "jamendo"
MIXOTIC = Path("data/mixotic/tracks")  # as written in the manifests
SOURCES = MANIFESTS / "mixotic_sources.csv"
TRANSITIONS = MANIFESTS / "mixotic_transitions.csv"
MIXOTIC_OUT = DATA / "analysis" / "mixotic"
MAX_CRASHES = 5  # in a row: then something is wrong with the setup, not with a track


@dataclass
class Job:
    audio: Path
    genre: str
    out: Path
    preview: Path | None = None


def pick_tracks(count: int | None, split: str) -> list[dict]:
    splits = {r["jamendo_id"]: r["split"] for r in read_csv(MANIFESTS / "jamendo_splits.csv")}
    tracks = [
        t
        for t in read_csv(MANIFESTS / "jamendo_tracks.csv")
        if (ROOT / t["file"]).exists() and (count is None or splits.get(t["jamendo_id"]) == split)
    ]
    if count is None:
        return tracks
    by_group = defaultdict(list)
    for t in sorted(tracks, key=lambda t: int(t["jamendo_id"])):
        by_group[t["genre_group"]].append(t)
    # Shuffle each group once and take the first ones, so a bigger count keeps the same
    # tracks and adds new ones.
    picked = []
    for group in sorted(by_group):
        random.Random(0).shuffle(by_group[group])
        picked += by_group[group][: max(1, count // len(by_group))]
    return picked


def is_current(path: Path) -> bool:
    """True if the track was already analysed with this version of the code."""
    if not path.exists():
        return False
    try:
        return json.loads(path.read_text())["analysis_version"] == ANALYSIS_VERSION
    except ValueError:  # a power cut can leave an empty or half written file
        return False


def is_done(job: Job) -> bool:
    return is_current(job.out) and (job.preview is None or job.preview.exists())


def jamendo_jobs(tracks: list[dict]) -> list[Job]:
    return [
        Job(
            audio=ROOT / t["file"],
            genre=t["genre_group"],
            out=OUT / f"{t['jamendo_id']}.json",
            preview=PREVIEWS / f"{t['jamendo_id']}.mp3",
        )
        for t in tracks
    ]


def mixotic_jobs() -> list[Job]:
    """The tracks on both sides of every trusted transition, each file once."""
    files = {(r["mix_number"], r["position"]): r["file"] for r in read_csv(SOURCES)}
    wanted = set()
    for t in read_csv(TRANSITIONS):
        if t["trusted"] == "1":
            mix = str(int(t["mix"]))
            wanted |= {files[mix, t["position_a"]], files[mix, t["position_b"]]}
    return [
        Job(ROOT / file, "edm", mixotic_analysis(file))
        for file in sorted(wanted)
        if (ROOT / file).exists()
    ]


def mixotic_analysis(file: str) -> Path:
    """Where the analysis of a Mixotic track is, from its `file` in the manifest."""
    track = Path(file).relative_to(MIXOTIC)
    return MIXOTIC_OUT / track.parent / f"{track.stem}.json"


def run(jobs: list[Job], device: str | None = None) -> list[str]:
    """Analyse what isn't done yet. Returns the tracks that failed, with the reason."""
    todo = [j for j in jobs if not is_done(j)]
    print(f"{len(jobs)} tracks, {len(todo)} to analyse")
    failed, crashes, started = [], 0, time.monotonic()
    for i, job in enumerate(todo, 1):
        before = time.monotonic()
        try:
            if is_current(job.out):  # stopped between the JSON and the preview
                result = load(job.out)
            else:
                result = analyse(job.audio, genre_group=job.genre, device=device)
                save(result, job.out)
            if job.preview:
                make_preview(result, job.preview)
        except Exception as e:  # one bad file must not stop a run of many hours
            failed.append(f"{job.audio.relative_to(ROOT)}: {e}")
            print(f"[{i}/{len(todo)}] failed: {failed[-1]}")
            crashes = 0 if isinstance(e, AudioError) else crashes + 1
            if crashes == MAX_CRASHES:
                raise SystemExit(f"Stopped: {MAX_CRASHES} tracks in a row crashed.") from e
            continue
        crashes = 0
        now = time.monotonic()
        hours_left = (now - started) / i * (len(todo) - i) / 3600
        print(
            f"[{i}/{len(todo)}] {job.genre:7} {result.summary()}"
            f" ({now - before:.0f} s, {hours_left:.1f} h left)"
        )
    return failed


def print_result(jobs: list[Job], failed: list[str]) -> None:
    done = [load(j.out) for j in jobs if is_current(j.out)]
    drifting = sum(not a.steady_tempo for a in done)
    uncertain = sum(a.downbeat_agreement < MIN_AGREEMENT for a in done)
    print(
        f"{len(done)}/{len(jobs)} analysed. Tempo drifts: {drifting}, bars uncertain: {uncertain}"
    )
    if failed:
        print(f"{len(failed)} failed:")
        for line in failed:
            print(f"  {line}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument(
        "--count",
        type=int,
        default=10,
        help="tracks in total, rounded to the same number per genre",
    )
    ap.add_argument("--all", action="store_true", help="every Jamendo track, all splits")
    ap.add_argument("--mixotic", action="store_true", help="the Mixotic tracks we train on")
    ap.add_argument("--split", default="train", choices=["train", "val", "test"])
    ap.add_argument("--device", help="cpu or mps (default: mps when available)")
    args = ap.parse_args()

    if args.mixotic:
        jobs = mixotic_jobs()
        if not jobs:  # only training needs them, and `make analyse-all` also fills the library
            print("No Mixotic audio found, so there is nothing to analyse.")
            return
    else:
        jobs = jamendo_jobs(pick_tracks(None if args.all else args.count, args.split))
    if not jobs:
        raise SystemExit("No audio found. Run `make data-jamendo` first.")
    print_result(jobs, run(jobs, args.device))


if __name__ == "__main__":
    main()
