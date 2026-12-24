"""Make the clips MixScorer learns from: good transitions, and the same ones with one mistake.

Good transitions come from two places:
    mixotic   where a real DJ left A and entered B (the trusted rows of mixotic_transitions.csv)
    jamendo   our own mixer on pairs that fit, the same number for every genre
The mistakes are in mistakes.py. Every clip, good or broken, is made from the source songs by
the same renderer and encoder, so the model can't learn the source or the recording quality.

Outputs:
    data/clips/<id>.mp3                    24 kHz mono: 20 s mixes, 10 s of A and of B alone
    ml/data/manifests/training_clips.csv   one row per mix: ids, bars, mistake, split, numbers

Rows with the same `group` are one transition: one "correct" row and one per mistake. The clips
of A and B alone are in the columns clip_a and clip_b. Clips that are already there are
skipped, so the run can be stopped and started again.

Usage (from backend/):
    uv run python ../ml/scripts/training_clips.py --plan    # only count, no audio
    uv run python ../ml/scripts/training_clips.py
"""

import argparse
import hashlib
import multiprocessing
import random
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, replace
from itertools import permutations
from pathlib import Path

import analyse_tracks
import numpy as np
from _common import DATA, MANIFESTS, ROOT, read_csv, write_csv
from make_splits import SPLITS, assign
from mistakes import (
    CORRECT,
    MISTAKES,
    Broken,
    Mix,
    b_beat,
    has_room,
    is_clean,
    on_phrase,
    transposed,
)

from downbeat.analysis import ANALYSIS_VERSION, Analysis, load
from downbeat.analysis.audio import Audio, decode
from downbeat.features.clips import MODEL_SR, entry_clip, exit_clip, mix_clip
from downbeat.features.transition import transition_features
from downbeat.mixing.candidates import find_candidates
from downbeat.mixing.fit import match_problems
from downbeat.mixing.plan import BEATS_PER_BAR, Candidate, MixPlan
from downbeat.mixing.rules import score_candidate
from downbeat.mixing.structure import phrase_starts
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import match_tempo
from downbeat.mixing.variants import make_plan
from downbeat.render.files import write_mp3
from downbeat.render.transition import render_transition

CLIPS = DATA / "clips"
SHEET = MANIFESTS / "training_clips.csv"
BITRATE = "96k"
CLIPS_VERSION = 1  # raise it when the sound of the clips changes, so all are made again
SEED = 0

PAIRS_PER_GENRE = {"train": 70, "val": 15, "test": 15}  # Jamendo pairs, by the genre of B
MAX_PER_SONG = 4  # times one song is used as A, and as B

# A technique for every length of a DJ's blend. Which one the DJ used is not known.
BLENDS = {4: "short_blend", 8: "short_blend", 16: "bass_swap", 32: "eq_blend"}
MAX_MOVE = 4  # bars from the DJ's point to a phrase start of A
MAX_OFF = 0.2  # bars that B may be off A's bars. One beat is 0.25
MARGIN_S = 13.0  # the 10 s that are heard, B up to 15 % faster, and some room for the effects
OTHER_TEMPO = 0.15  # the mix and our analysis count beats at a different level (half or double)


@dataclass
class Transition:
    group: str
    source: str
    split: str
    song_a: str
    song_b: str
    mix: Mix


# Mixotic


def song_names(source: dict) -> set[str]:
    """A song can be in two mixes as the same file, or as the same artist and title."""

    def plain(text: str) -> str:
        return re.sub(r"[\W_]+", "", text.lower())

    title = re.sub(r"^[\W\d_]+", "", source["ia_title"]) or source["ia_title"]
    return {
        f"{source['ia_identifier']}/{source['ia_file']}",
        f"{plain(source['artist'])}/{plain(title)}",
    }


def mixotic_rows() -> list[dict]:
    """The trusted transitions with their two sources and a split.

    All mixes of a DJ go to one split. A song in two splits would be a leak, so a transition is
    left out if one of its songs is also in a smaller split.
    """
    djs = {m["number"]: m["dj"] for m in read_csv(MANIFESTS / "mixotic_mixes.csv")}
    sources = {(s["mix_number"], s["position"]): s for s in read_csv(analyse_tracks.SOURCES)}
    rows = [t for t in read_csv(analyse_tracks.TRANSITIONS) if t["trusted"] == "1"]
    for t in rows:
        t["a"], t["b"] = (sources[str(int(t["mix"])), t[f"position_{x}"]] for x in "ab")
        t["dj"] = djs[str(int(t["mix"]))]
        t["songs"] = song_names(t["a"]) | song_names(t["b"])
    split = assign([{"artist_id": t["dj"], "genre_group": "edm"} for t in rows], SEED)

    kept, taken = [], set()
    for name in ("test", "val", "train"):
        mine = [t | {"split": name} for t in rows if split[t["dj"]] == name]
        kept += [t for t in mine if not t["songs"] & taken]
        taken |= {song for t in kept for song in t["songs"]}
    return kept


def dj_mix(row: dict, a: Analysis, b: Analysis) -> Mix | str:
    """The DJ's transition as a mix for our renderer, or why there is none.

    The alignment knows the last beat where A alone was clearly heard (cue_out_a) and the first
    where B was (cue_in_b). In between neither song was clear, because both were playing: that
    is the blend, and `length_beats` is its length as a negative number. If the cues overlap
    instead, the alignment was often a few bars off in our tests, so we leave those out.
    Inside the blend both play at the same tempo, so the two cues tell us which bar of B was on
    which bar of A. We keep that, rounded to whole bars, and start at the nearest phrase of A,
    because the cues are only exact to about 8 beats.
    """
    tempo = match_tempo(a, b)
    if not tempo.matched:
        return "tempo"
    beats = -int(row["length_beats"])
    if beats < 0:
        return "cues overlap"
    seconds = float(row["mix_start_s"]) - float(row["mix_end_s"])
    if beats >= 8 and abs(beats / seconds * 60 / a.bpm - 1) > OTHER_TEMPO:
        return "half or double tempo"

    def bar_at(track: Analysis, seconds: float) -> float:
        return (seconds - track.bars[0]) * track.bpm / 60 / BEATS_PER_BAR

    together = beats / BEATS_PER_BAR
    start_a = bar_at(a, float(row["cue_out_a_s"]))
    start_b = bar_at(b, float(row["cue_in_b_s"])) - together * tempo.b_bars_per_bar
    # The DJ put bar on bar. If they don't meet here, the alignment slipped by some beats.
    off = start_b - start_a * tempo.b_bars_per_bar
    if abs(off - round(off)) > MAX_OFF:
        return "bars don't meet"

    def bar_of_b(bar_a: float) -> int:
        return round(start_b + (bar_a - start_a) * tempo.b_bars_per_bar)

    for length in sorted(BLENDS, key=lambda n: abs(n - together)):
        start = start_a + max(0, together - length) / 2  # the middle of a very long one
        start = max(start, start_a - start_b / tempo.b_bars_per_bar)  # B must have started
        for exit_bar in sorted(phrase_starts(a), key=lambda bar: abs(bar - start)):
            if abs(exit_bar - start) > MAX_MOVE:
                break
            mix = Mix(a, b, tempo, Candidate(BLENDS[length], exit_bar, bar_of_b(exit_bar), length))
            if has_room(mix) and is_clean(mix):
                return mix
    return "no clean place"


def mixotic_transitions() -> list[Transition]:
    found, left_out = [], Counter()
    for row in mixotic_rows():
        paths = [analyse_tracks.mixotic_analysis(row[x]["file"]) for x in "ab"]
        if not all(analyse_tracks.is_current(p) for p in paths):
            left_out["not analysed"] += 1
            continue
        a, b = map(load, paths)
        mix = dj_mix(row, a, b)
        if isinstance(mix, str):
            left_out[mix] += 1
            continue
        songs = [f"{row['mix']}/{row[f'position_{x}']}" for x in "ab"]
        group = f"mixotic-{row['mix']}-{row['position_a']}"
        found.append(Transition(group, "mixotic", row["split"], *songs, mix))
    print(f"Mixotic: {len(found)} transitions, left out: {dict(left_out)}")
    if found:
        # Near 1/8 would mean that the recovered bars are random.
        on = sum(t.mix.c.entry_bar in phrase_starts(t.mix.b) for t in found)
        print(f"  B enters at a phrase start in {on} of them")
    return found


# Jamendo


def pick_pairs(tracks: dict[str, Analysis], split: str) -> list[tuple[str, str]]:
    """Random pairs that fit, the same every run, with as many into every genre."""
    fitting = [
        (x, y)
        for x, y in permutations(sorted(tracks), 2)
        if match_tempo(tracks[x], tracks[y]).matched and not match_problems(tracks[x], tracks[y])
    ]
    # A random order that stays when a song is added, so the clips made before can be used again.
    fitting.sort(key=lambda p: random.Random(f"{SEED}-{p[0]}-{p[1]}").random())
    # Pairs inside one genre first, because results are also reported without one genre.
    fitting.sort(key=lambda p: tracks[p[0]].genre_group != tracks[p[1]].genre_group)
    picked, as_a, as_b, per_genre = [], Counter(), Counter(), Counter()
    for x, y in fitting:
        genre = tracks[y].genre_group
        if (
            per_genre[genre] < PAIRS_PER_GENRE[split]
            and as_a[x] < MAX_PER_SONG
            and as_b[y] < MAX_PER_SONG
        ):
            picked.append((x, y))
            as_a[x] += 1
            as_b[y] += 1
            per_genre[genre] += 1
    print(f"Jamendo {split}: {len(tracks)} songs, {len(fitting)} pairs fit, {dict(per_genre)}")
    return picked


def best_mix(a: Analysis, b: Analysis, techniques: list[str]) -> Mix | None:
    """The best clean mix by B0's score, with the first of these techniques that has one."""
    tempo = match_tempo(a, b)
    candidates = find_candidates(a, b, tempo)
    for name in techniques:
        mixes = [Mix(a, b, tempo, c) for c in candidates if c.technique == name]
        mixes = [m for m in mixes if has_room(m) and is_clean(m) and on_phrase(m)]
        if mixes:
            return max(mixes, key=lambda m: score_candidate(a, b, m.c, tempo)[0])
    return None


def jamendo_transitions() -> list[Transition]:
    """One blend and one switch for every pair.

    The technique is drawn at random. The five mixes of the app would nearly all be long blends,
    and then the model would never hear a good cut.
    """
    by_split = defaultdict(dict)
    for row in read_csv(MANIFESTS / "jamendo_splits.csv"):
        path = analyse_tracks.OUT / f"{row['jamendo_id']}.json"
        if analyse_tracks.is_current(path):
            by_split[row["split"]][row["jamendo_id"]] = load(path)
    found = []
    for split in SPLITS:
        tracks = by_split[split]
        for x, y in pick_pairs(tracks, split):
            rng = random.Random(f"{SEED}-{x}-{y}")
            for kind, overlaps in (("blend", True), ("switch", False)):
                names = [name for name, t in TECHNIQUES.items() if t.overlaps == overlaps]
                rng.shuffle(names)
                mix = best_mix(tracks[x], tracks[y], names)
                if mix:
                    group = f"jamendo-{x}-{y}-{kind}"
                    found.append(Transition(group, "jamendo", split, x, y, mix))
    print(f"Jamendo: {len(found)} transitions")
    return found


# Recipes


def clip_id(*parts) -> str:
    """A name that says nothing about the clip, and changes when its sound would change."""
    text = "|".join(map(str, (CLIPS_VERSION, ANALYSIS_VERSION, *parts)))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def recipe(t: Transition, kind: str, broken: Broken, semitones: tuple[int, int]) -> dict:
    """One row of the manifest. render_row() makes the clip from it."""
    a, b = (replace(x, camelot=transposed(x.camelot, s))
            for x, s in zip((t.mix.a, t.mix.b), semitones, strict=True))  # fmt: skip
    c = broken.c
    plan = make_plan(a, b, c, t.mix.tempo)
    shift_s = broken.shift_beats * b_beat(t.mix)
    row = {
        "group": t.group,
        "kind": kind,
        "source": t.source,
        "split": t.split,
        "song_a": t.song_a,
        "song_b": t.song_b,
        "genre_a": a.genre_group,
        "genre_b": b.genre_group,
        "technique": c.technique,
        "exit_bar": c.exit_bar,
        "entry_bar": c.entry_bar,
        "length_bars": c.length_bars,
        "lead_bars": c.lead_bars,
        "exit_s": a.bars[c.exit_bar],
        "entry_s": b.bars[c.entry_bar],
        "b_rate": round(plan.b_rate * broken.speed, 6),
        "b_shift_s": round(shift_s, 4),
        "semitones_a": semitones[0],
        "semitones_b": semitones[1],
    }
    clip = {
        "clip": clip_id(*row.values(), a.lufs, b.lufs, a.bpm),
        "clip_a": clip_id("a", t.group, row["song_a"], row["exit_s"], semitones[0]),
        "clip_b": clip_id("b", t.group, row["song_b"], row["entry_s"], semitones[1]),
    }
    return clip | row | transition_features(a, b, plan)


def recipes(t: Transition) -> list[dict]:
    """The correct version first, then one row for every mistake that can be made."""
    rng = random.Random(f"{SEED}-{t.group}")  # its own, so other transitions can't change it
    broken = {kind: make(t.mix, rng) for kind, make in MISTAKES.items()}
    broken = {kind: change for kind, change in broken.items() if change}
    if not broken:
        return []
    # Changing the pitch leaves traces in the sound. If only the key mistake had them, the model
    # would learn those. So half of these transitions are played a semitone off as a whole, and
    # there the mistake is that B is not. Either way B is moved in half of the good clips and
    # in half of the clips with a wrong key.
    step = broken["key"].key_shift if "key" in broken else 0
    whole = rng.choice((0, step))
    rows = [recipe(t, CORRECT, Broken(t.mix.c), (whole, whole))]
    for kind, change in broken.items():
        semitones = (whole, step - whole) if kind == "key" else (whole, whole)
        rows.append(recipe(t, kind, change, semitones))
    return rows


# Audio


def transpose(samples: np.ndarray, sr: int, semitones: int) -> np.ndarray:
    from python_stretch.Signalsmith import Stretch

    stretch = Stretch(0)
    stretch.preset(2, sr)
    stretch.setTransposeSemitones(semitones)
    return stretch.process(np.ascontiguousarray(samples.T, dtype=np.float32)).T


def excerpt(audio: Audio, track: Analysis, bar: int, bars_to_middle: float, semitones: int):
    """The part of a song that is heard, transposed, with bar times that fit it.

    That is 10 s before the bar and 10 s after the middle of the mix. The rest would only take
    time, so the renderer gets silence for it.
    """
    middle = track.bars[bar] + bars_to_middle * BEATS_PER_BAR * 60 / track.bpm
    first = max(0, int((track.bars[bar] - MARGIN_S) * audio.sr))
    samples = audio.samples[first : int((middle + MARGIN_S) * audio.sr)]
    if semitones:
        samples = transpose(samples, audio.sr, semitones)
    start_s = first / audio.sr
    return Audio(samples, audio.sr), replace(track, bars=[t - start_s for t in track.bars])


def render_row(row: dict, audio_a: Audio, audio_b: Audio, a: Analysis, b: Analysis) -> list:
    """The three clips of one row, as (id, samples)."""
    c = Candidate(
        row["technique"], row["exit_bar"], row["entry_bar"], row["length_bars"], row["lead_bars"]
    )
    tempo = match_tempo(a, b)
    half = c.length_bars / 2
    audio_a, a = excerpt(audio_a, a, c.exit_bar, half, row["semitones_a"])
    audio_b, b = excerpt(audio_b, b, c.entry_bar, half * tempo.b_bars_per_bar, row["semitones_b"])

    plan: MixPlan = replace(make_plan(a, b, c, tempo), b_rate=row["b_rate"])
    if row["kind"] == "bass":
        plan.ramps = [r for r in plan.ramps if r.control != "low"]
    # The renderer is told that B's bars start a little later than they do.
    b_shifted = replace(b, bars=[t + row["b_shift_s"] for t in b.bars])
    mix = render_transition(audio_a, audio_b, a, b_shifted, plan)
    return [
        (row["clip"], mix_clip(mix, audio_a.sr, a, plan)),
        (row["clip_a"], exit_clip(audio_a, a, c.exit_bar)),
        (row["clip_b"], entry_clip(audio_b, b, c.entry_bar)),
    ]


def clip_path(name: str) -> Path:
    return CLIPS / f"{name}.mp3"


def render_group(rows: list[dict], a: Analysis, b: Analysis) -> int:
    """Make the clips of one transition that aren't there yet. Returns how many mixes."""
    todo = [
        r
        for r in rows
        if not all(clip_path(r[name]).exists() for name in ("clip", "clip_a", "clip_b"))
    ]
    if not todo:
        return 0
    audio_a, audio_b = decode(a.file), decode(b.file)
    for row in todo:
        for name, samples in render_row(row, audio_a, audio_b, a, b):
            if not clip_path(name).exists():
                write_mp3(samples, MODEL_SR, clip_path(name), BITRATE)
    return len(todo)


def render_all(groups: list[tuple[Transition, list[dict]]], jobs: int) -> set[str]:
    """Returns the groups that failed. They are left out of the manifest."""
    failed, mixes, started = set(), 0, time.monotonic()
    pool = ProcessPoolExecutor(jobs)
    running = {pool.submit(render_group, rows, t.mix.a, t.mix.b): t for t, rows in groups}
    try:
        for done, future in enumerate(as_completed(running), 1):
            try:
                mixes += future.result()
            except BrokenProcessPool:
                raise SystemExit("A process died, maybe out of memory. Try fewer --jobs.") from None
            except Exception as e:  # one bad file must not stop a long run
                failed.add(running[future].group)
                print(f"  {running[future].group} failed: {type(e).__name__}: {e}")
            if done % 20 == 0 or done == len(groups):
                minutes = (time.monotonic() - started) / 60
                left = minutes / done * (len(groups) - done)
                print(f"[{done}/{len(groups)}] {mixes} new mixes, about {left:.0f} min left")
    except KeyboardInterrupt:
        # Waiting for them can hang after Ctrl-C. A half written clip is never used.
        for process in multiprocessing.active_children():
            process.kill()
        raise SystemExit("Stopped. Run it again to go on.") from None
    finally:
        pool.shutdown(cancel_futures=True)
    return failed


def print_counts(rows: list[dict]) -> None:
    table = Counter((r["kind"], r["split"]) for r in rows)
    print(f"{'':10}" + "".join(f"{s:>7}" for s in SPLITS))
    for kind in (CORRECT, *MISTAKES):
        print(f"{kind:10}" + "".join(f"{table[kind, s]:7}" for s in SPLITS))
    correct = [r for r in rows if r["kind"] == CORRECT]
    genres = Counter((r["genre_b"], r["source"]) for r in correct)
    print("Transitions by genre of B: " + ", ".join(f"{g} {s} {n}" for (g, s), n in genres.items()))
    songs = {r[c] for r in rows for c in ("clip_a", "clip_b")}
    seconds = 20 * len(rows) + 10 * len(songs)
    print(f"{len(rows)} mixes and {len(songs)} song clips, {seconds * 12000 / 1e9:.2f} GB")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--plan", action="store_true", help="count the clips, make nothing")
    ap.add_argument("--jobs", type=int, default=4, help="transitions rendered at the same time")
    args = ap.parse_args()

    transitions = mixotic_transitions() + jamendo_transitions()
    groups = [(t, rows) for t in transitions if (rows := recipes(t))]
    if not groups:
        raise SystemExit("No analysed songs that fit together. Run `make analyse-all` first.")
    if args.plan:
        print_counts([r for _, rows in groups for r in rows])
        return

    failed = render_all(groups, args.jobs)
    made = [r for t, rows in groups if t.group not in failed for r in rows]
    write_csv(SHEET, made)
    wanted = {r[c] for _, rows in groups for r in rows for c in ("clip", "clip_a", "clip_b")}
    for old in CLIPS.glob("*.mp3"):
        if old.stem not in wanted:  # from an earlier version of a recipe
            old.unlink()
    print_counts(made)
    print(f"Saved {SHEET.relative_to(ROOT)}, {len(failed)} transitions failed")


if __name__ == "__main__":
    main()
